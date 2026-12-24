@echo off
rem Run Jarvis's speech recognition and voice on an NVIDIA GPU (RTX cards).
rem Needs only an up-to-date NVIDIA driver: the CUDA 12 and cuDNN 9 libraries come from pip,
rem so there is no CUDA Toolkit to install. Run this once, from the jarvis-assistant folder.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Make the .venv first, as in the README.
  exit /b 1
)
nvidia-smi >nul 2>&1 || echo Warning: nvidia-smi not found. Update the NVIDIA driver from nvidia.com first.
.venv\Scripts\python -m pip uninstall -y onnxruntime
.venv\Scripts\python -m pip install "onnxruntime-gpu[cuda,cudnn]==1.26.0" nvidia-cublas-cu12
.venv\Scripts\python -m jarvis.gpu
