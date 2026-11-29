#!/bin/sh
# Installs SPLITTER on a Pi 5 (run from /opt/splitter as metalshop, uses sudo).
set -e
sudo apt-get install -y python3-kms++
mkdir -p /opt/splitter/bin
ln -sf /usr/bin/python3 /opt/splitter/bin/python3-s1
sudo cp systemd/splitter.service systemd/strings-1.service /etc/systemd/system/
sudo mkdir -p /etc/systemd/system/strings.service.d
sudo cp systemd/strings-splitter.conf /etc/systemd/system/strings.service.d/splitter.conf
sudo systemctl daemon-reload
sudo systemctl enable --now splitter.service
sudo systemctl restart strings.service
sudo systemctl enable --now strings-1.service
