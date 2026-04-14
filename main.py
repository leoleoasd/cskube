"""Launch kubectl exec sessions for all pods of a Kubernetes job in iTerm2 split panes
with broadcast keyboard input.

Inspired by csshi. Requires iTerm2 and its Python API.

Usage:
    cskube <job-name> [options]
    cskube -l <label-selector> [options]

Examples:
    cskube tool-call-megatron-test
    cskube tool-call-megatron-test -n default
    cskube -l job=megatron
    cskube tool-call-megatron-test --no-broadcast
    cskube tool-call-megatron-test -c "nvidia-smi"
"""

import argparse
import asyncio
import json
import subprocess
import sys
from math import ceil, floor, sqrt
from os.path import basename

import shutil

import iterm2
from AppKit import NSWorkspace
from iterm2.profile import TitleComponents

session_name_prefix = "\u2064"
debugging = False
kubectl_path = shutil.which("kubectl") or "kubectl"


def error(message):
    sys.stderr.write(f"ERROR: {message}\n")
    sys.exit(1)


def debug(message):
    if debugging:
        sys.stderr.write(f"DEBUG: {message}\n")


def get_pods(job_name, namespace, label_selector):
    """Get list of running pod names for a job."""
    cmd = [kubectl_path, "get", "pods", "-o", "json"]
    if namespace:
        cmd.extend(["-n", namespace])
    if label_selector:
        cmd.extend(["-l", label_selector])
    else:
        cmd.extend(["-l", f"training.kubeflow.org/job-name={job_name}"])

    debug(f"Running: {' '.join(cmd)}")
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    except subprocess.CalledProcessError as e:
        error(f"kubectl failed: {e.stderr.strip()}")

    data = json.loads(result.stdout)
    pods = []
    for item in data.get("items", []):
        phase = item["status"].get("phase", "")
        name = item["metadata"]["name"]
        if phase == "Running":
            pods.append(name)
        else:
            debug(f"Skipping pod {name} (phase={phase})")

    pods.sort()
    return pods


def build_exec_cmd(pod, namespace, container, shell, command):
    """Build the kubectl exec command string for a pod."""
    cmd = [kubectl_path, "exec", "-it"]
    if namespace:
        cmd.extend(["-n", namespace])
    if container:
        cmd.extend(["-c", container])
    cmd.append(pod)
    cmd.append("--")
    if command:
        cmd.extend(["bash", "-c", command])
    else:
        cmd.append(shell)
    return " ".join(cmd)


def compute_columns(count, columns_arg, rows_arg):
    """Compute grid columns."""
    floor_square = floor(sqrt(count))
    if columns_arg:
        return min(columns_arg, count)
    if rows_arg:
        return ceil(count / rows_arg)
    return max(floor_square, 1)


def gen_exec_profile():
    """iTerm profile for kubectl exec panes."""
    profile = iterm2.LocalWriteOnlyProfile()
    profile.set_title_components([TitleComponents.SESSION_NAME])
    profile.set_allow_title_setting(False)
    profile.set_use_custom_command("Yes")
    profile.set_close_sessions_on_end(False)
    return profile


async def sessions_run(connection):
    """Open iTerm2 panes and run kubectl exec on each pod."""
    global pods, exec_cmds, cols, rows, broadcast, sleep_time

    NSWorkspace.sharedWorkspace().launchApplication_("iTerm")

    shell_path = "/bin/bash"
    exec_string = f"{shell_path} -l -c '{{cmd}}'"
    profile = gen_exec_profile()

    debug("Connecting to iTerm")
    app = await iterm2.async_get_app(connection)
    debug("Connected")

    host_ind = 0

    # Launch the first pane
    debug(f"Launching pane for {pods[host_ind]}")
    profile.set_command(exec_string.format(cmd=exec_cmds[host_ind]))
    profile.set_name(f"{session_name_prefix}{pods[host_ind]}")
    myterm = await iterm2.Window.async_create(
        connection, profile_customizations=profile
    )
    tab = myterm.current_tab

    # Launch the rest of the first row
    column_heads = [tab.current_session]
    for _ in range(cols - 1):
        await asyncio.sleep(sleep_time)
        host_ind += 1
        debug(f"Splitting pane for {pods[host_ind]}")
        profile.set_command(exec_string.format(cmd=exec_cmds[host_ind]))
        profile.set_name(f"{session_name_prefix}{pods[host_ind]}")
        column_heads.append(
            await tab.current_session.async_split_pane(
                vertical=True, profile_customizations=profile
            )
        )

    # Create remaining rows
    column_tails = column_heads.copy()
    for _ in range(rows - 1):
        for j in range(cols):
            host_ind += 1
            if host_ind < len(pods):
                await asyncio.sleep(sleep_time)
                debug(f"Splitting pane for {pods[host_ind]}")
                profile.set_command(exec_string.format(cmd=exec_cmds[host_ind]))
                profile.set_name(f"{session_name_prefix}{pods[host_ind]}")
                last = await column_tails[j].async_split_pane(
                    vertical=False, profile_customizations=profile
                )
                column_tails[j] = last

    # Enable broadcast
    if broadcast:
        domain = iterm2.broadcast.BroadcastDomain()
        for session in tab.sessions:
            domain.add_session(session)
        bc_domains = app.broadcast_domains
        bc_domains.append(domain)
        debug("Enabling input broadcast")
        await iterm2.async_set_broadcast_domains(connection, bc_domains)

    # Tidy up
    debug("Arranging panes")
    await iterm2.MainMenu.async_select_menu_item(
        connection, "Arrange Split Panes Evenly"
    )
    await tab.sessions[0].async_activate()


def main():
    global pods, exec_cmds, cols, rows, broadcast, sleep_time, debugging

    parser = argparse.ArgumentParser(
        description="Run kubectl exec on all pods of a job in iTerm2 split panes with broadcast input."
    )
    parser.add_argument(
        "job_name",
        nargs="?",
        help="Kubernetes job name (used to select pods via job-name label)",
    )
    parser.add_argument(
        "-l",
        "--selector",
        dest="selector",
        help="Label selector to find pods (e.g. 'job=megatron'). Overrides job_name.",
    )
    parser.add_argument(
        "-n",
        "--namespace",
        dest="namespace",
        help="Kubernetes namespace",
    )
    parser.add_argument(
        "-k",
        "--container",
        dest="container",
        help="Container name (if pod has multiple containers)",
    )
    parser.add_argument(
        "--shell",
        dest="shell",
        default="bash",
        help="Shell to exec into. Defaults to 'bash'",
    )
    parser.add_argument(
        "-c",
        "--command",
        dest="command",
        help="Run a command instead of an interactive shell",
    )
    parser.add_argument(
        "--no-broadcast",
        dest="nobroadcast",
        action="store_true",
        help="Don't enable input broadcast",
    )
    parser.add_argument(
        "-s",
        "--sleep",
        dest="sleep",
        default=0.1,
        type=float,
        help="Sleep between pane creation. Defaults to 0.1s",
    )
    parser.add_argument(
        "-C",
        "--columns",
        dest="columns",
        type=int,
        help="Maximum columns in the grid",
    )
    parser.add_argument(
        "-R",
        "--rows",
        dest="rows",
        type=int,
        help="Maximum rows in the grid",
    )
    parser.add_argument(
        "-d",
        "--debug",
        dest="debug",
        action="store_true",
        help="Enable debug output",
    )

    args = parser.parse_args()
    debugging = args.debug

    if not args.job_name and not args.selector:
        parser.print_usage()
        error("Either a job name or -l <selector> is required.")

    pods = get_pods(args.job_name, args.namespace, args.selector)
    if not pods:
        error("No running pods found.")

    print(f"Found {len(pods)} running pod(s): {', '.join(pods)}")

    exec_cmds = [
        build_exec_cmd(pod, args.namespace, args.container, args.shell, args.command)
        for pod in pods
    ]
    for cmd in exec_cmds:
        debug(f"Command: {cmd}")

    cols = compute_columns(len(pods), args.columns, args.rows)
    rows = ceil(len(pods) / cols)
    broadcast = not args.nobroadcast
    sleep_time = args.sleep

    debug(f"Grid: {cols}x{rows}, broadcast={broadcast}")
    iterm2.run_until_complete(sessions_run)


if __name__ == "__main__":
    main()
