#!/bin/sh
# Give this board its own address only, and its own hostname.
#   sh set-identity.sh 102 pynq1
set -eu
ADDR=$1
NAME=$2
printf 'auto eth0\niface eth0 inet static\naddress 192.168.1.%s\nnetmask 255.255.255.0\ngateway 192.168.1.1\n' "$ADDR" \
    > /etc/network/interfaces.d/eth0
[ -f /etc/network/interfaces.d/eth0.bak ] && mv /etc/network/interfaces.d/eth0.bak /etc/network/interfaces.d/eth0.bak.off
hostnamectl set-hostname "$NAME"
echo "identity -> $NAME 192.168.1.$ADDR"
