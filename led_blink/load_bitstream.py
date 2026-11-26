import paramiko
import scp
import os
import time

HOST = "192.168.1.102"
USER = "xilinx"
PASS = "xilinx"
BIT_PATH = r"C:\pynq\all_projects\led_blink_PynqZ2\led_blink_PynqZ2\led_blink_PynqZ2.runs\impl_1\led_blink.bit"
REMOTE_BIT = "/home/xilinx/led_blink.bit"

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
print("Connecting...")
ssh.connect(HOST, username=USER, password=PASS, timeout=10)
print("Connected\n")

transport = ssh.get_transport()

# 1. Upload bitstream
print("Uploading bitstream...")
with scp.SCPClient(transport) as scp_client:
    scp_client.put(BIT_PATH, REMOTE_BIT)
print("  Done\n")

# 2. Write the load script — use Bitstream class (no HWH needed)
print("Writing load script...")
load_code = '''import os
os.environ["XILINX_XRT"] = "/usr"
os.environ["XILINX_PLATFORM"] = "zynq-pynq"
from pynq import Bitstream
print("Loading bitstream...")
try:
    bl = Bitstream("/home/xilinx/led_blink.bit")
    bl.download()
    print("Bitstream loaded successfully!")
except Exception as e:
    print(f"Error: {e}")
import traceback
'''
stdin, stdout, stderr = ssh.exec_command(f"cat > /home/xilinx/load_led.py << 'ENDSCRIPT'\n{load_code}ENDSCRIPT\n")
stdin.close()
stdout.read()
stderr.read()
print("  Script written\n")

# 3. Run it with streaming reads
print("Running load script as root...")
cmd = f"echo '{PASS}' | sudo -S bash -c \"source /etc/profile.d/pynq_venv.sh; source /etc/profile.d/xrt_setup.sh; python3 /home/xilinx/load_led.py 2>&1\""
print(f"  Command started\n")

stdin, stdout, stderr = ssh.exec_command(cmd, timeout=300)

# Read output in small chunks with short timeout so we don't block forever
output = ""
for _ in range(1800):  # up to 1800 * 0.2s = 6 minutes
    try:
        chunk = stdout.channel.recv(4096).decode()
        if chunk:
            print(chunk, end="", flush=True)
            output += chunk
            time.sleep(0.1)
    except socket.timeout:
        # Check if process is still running
        if stdout.channel.recv_exit_status() is not None:
            break
        continue
    except Exception:
        break

print(f"\n=== Status: {stdout.channel.recv_exit_status()} ===")

import socket

ssh.close()
print("\nDone. Check your board LEDs!")
