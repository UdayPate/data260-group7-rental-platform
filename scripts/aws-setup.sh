#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu 24.04 server (AWS EC2) for the Xenia Docker stack.
#
#   bash scripts/aws-setup.sh        (as the normal "ubuntu" user; it uses sudo where needed)
#
# What it does (safe to run again: every step checks first):
#   1. installs git, Docker Engine and the Docker Compose plugin from Docker's official apt repository
#   2. lets the current user run `docker` without sudo (takes effect after you log out and back in)
#   3. adds a 2 GB swap file, so a short memory peak (the first image build) doesn't kill a container
# Guide: docs/deploy-aws.md
set -euo pipefail

echo "== 1/3 Docker =="
if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then
  echo "Docker and the compose plugin are already installed: $(docker --version)"
else
  sudo apt-get update -y
  sudo apt-get install -y ca-certificates curl git
  sudo install -m 0755 -d /etc/apt/keyrings
  sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  sudo chmod a+r /etc/apt/keyrings/docker.asc
  # shellcheck disable=SC1091  # /etc/os-release only exists on the server
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
  sudo apt-get update -y
  sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  sudo systemctl enable --now docker
fi

echo "== 2/3 docker without sudo =="
if grep -qw docker <<< "$(id -nG "$USER")"; then
  echo "$USER is already in the docker group"
else
  sudo usermod -aG docker "$USER"
  echo "Added $USER to the docker group: LOG OUT AND BACK IN (exit, then connect again) before using docker."
fi

echo "== 3/3 2 GB swap =="
if grep -q /swapfile <<< "$(sudo swapon --show)"; then
  echo "Swap is already on"
else
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo
echo "Done. Docker: $(docker --version)"
echo "Compose:  $(docker compose version)"
free -h | sed -n '1,3p'
echo
echo "Next (docs/deploy-aws.md step 6): log out and back in, then git clone the repo and run: docker compose up -d --build"
