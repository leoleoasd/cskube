# cskube

`kubectl exec` into all pods of a Kubernetes job in iTerm2 split panes with broadcast keyboard input.

Based on [csshi](https://github.com/ilikejam/csshi) by David Stark.

## Install

```
uv tool install git+https://github.com/leoleoasd/cskube.git
```

## Usage

```
cskube <job-name> [options]
```

### Examples

```bash
# Exec into all pods of a job
cskube my-training-job

# Specify namespace
cskube my-training-job -n default

# Use a label selector instead of job name
cskube -l job=megatron

# Run a command on all pods
cskube my-training-job -c "nvidia-smi"

# Disable broadcast (no shared keyboard input)
cskube my-training-job --no-broadcast
```

### Options

```
positional arguments:
  job_name              Kubernetes job name

optional arguments:
  -l, --selector        Label selector to find pods
  -n, --namespace       Kubernetes namespace
  -k, --container       Container name (if pod has multiple containers)
  --shell               Shell to exec into (default: bash)
  -c, --command         Run a command instead of an interactive shell
  --no-broadcast        Don't enable input broadcast
  -s, --sleep           Sleep between pane creation (default: 0.1s)
  -C, --columns         Maximum columns in the grid
  -R, --rows            Maximum rows in the grid
  -d, --debug           Enable debug output
```

## License

GPL-2.0 - See [LICENSE](LICENSE) for details.
