# Windows 11 Setup

This guide targets Windows 11 with PowerShell. Commands are intended to be run from a normal user terminal unless stated otherwise.

## Recommended layout

Keep source code and large model files separate:

```text
D:\AI\
  AgentForge\       # source repository
  Models\           # model weights, managed by Ollama
  Data\             # local runtime data and SQLite files
  Projects\         # agent workspaces
```

Use an SSD for active databases, caches, and frequently accessed projects where possible. HDD storage is acceptable for model archives but increases model loading time.

## Check hardware

```powershell
nvidia-smi
Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores, NumberOfLogicalProcessors
Get-CimInstance Win32_ComputerSystem | Select-Object @{N="RAM_GB";E={[math]::Round($_.TotalPhysicalMemory/1GB,2)}}
Get-PhysicalDisk | Format-Table FriendlyName, MediaType, Size -AutoSize
```

GPU memory reported by `nvidia-smi` is the authoritative starting point for dedicated NVIDIA VRAM. Windows `Win32_VideoController.AdapterRAM` may not report the full dedicated memory correctly.

## Ollama model directory

After creating the target directory, configure Ollama's `OLLAMA_MODELS` user environment variable to point to it, then restart Ollama. Confirm the effective location using Ollama's documentation for the installed version.

Example:

```powershell
New-Item -ItemType Directory -Force D:\AI\Models
[Environment]::SetEnvironmentVariable("OLLAMA_MODELS", "D:\AI\Models", "User")
```

Do not move or delete an existing model directory while Ollama is running. Verify that models remain visible with `ollama list` after restarting the service.

## Docker Desktop

If Docker CLI reports that it cannot connect to `dockerDesktopLinuxEngine`, the CLI is installed but the Docker Desktop Linux engine is not available. Start Docker Desktop and wait for the engine to finish starting.

Check:

```powershell
docker version
wsl --status
wsl --list --verbose
```

Do not assume Docker is healthy merely because `docker --version` prints a client version.

## Disk space

Before enabling Docker or downloading models, ensure adequate free space on the system drive and configure Docker's disk image location through Docker Desktop settings where supported. Do not manually move Docker's internal data folders while Docker is running.

## GPU support

Ollama's Windows NVIDIA support depends on a compatible driver and supported hardware. Verify actual GPU use during inference with:

```powershell
nvidia-smi
```

A 6 GB GPU should be treated as a constrained inference target. Start with a small quantized model and a modest context length.
