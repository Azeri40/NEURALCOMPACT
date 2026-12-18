FROM ubuntu:26.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get -o Acquire::Retries=3 -o Acquire::http::Timeout=30 update && apt-get -o Acquire::Retries=3 -o Acquire::http::Timeout=30 install -y --no-install-recommends ca-certificates curl gcc ngspice python3 python3-venv zstd libgomp1 && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/lab
ENV PATH="/opt/lab/bin:$PATH"
COPY requirements.txt /tmp/requirements.txt
RUN python -m pip install --no-cache-dir 'torch>=2.6,<3' --index-url https://download.pytorch.org/whl/cpu && python -m pip install --no-cache-dir -r /tmp/requirements.txt
WORKDIR /lab
ENV PYTHONUNBUFFERED=1 NC_CONTAINER=1 PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 NC_TOOLS=/state/tools HOME=/state
CMD ["python", "setup/launch.py"]
