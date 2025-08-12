# mikrotik_monitoring.py (v2.4 - Gemini Edition - Final Template Fix)
import threading
import time
import json
import os
from datetime import datetime, timedelta, timezone
from flask import Flask, jsonify, render_template_string
import librouteros
from librouteros.exceptions import ConnectionClosed, TrapError

# --- Konfigurasi ---
CONFIG_PATH = "config.json"
# Jika config.json tidak ada, buat dengan nilai default
if not os.path.exists(CONFIG_PATH):
    print(f"File konfigurasi {CONFIG_PATH} tidak ditemukan. Membuat file baru dengan nilai default.")
    default_cfg = {
        "router": {
            "host": "192.168.88.1",
            "username": "admin",
            "password": "",
            "port": 8728
        },
        "poll_interval": 1
    }
    with open(CONFIG_PATH, "w") as f:
        json.dump(default_cfg, f, indent=4)

# Muat konfigurasi dari file
with open(CONFIG_PATH) as f:
    cfg = json.load(f)
    POLL_INTERVAL = cfg.get("poll_interval", 5)
    R_CONF = cfg.get("router", {})

# --- Status Global ---
state = {
    "status": "Menginisialisasi...",
    "error_message": None,
    "last_update": None,
    "router_info": {},
    "interfaces": [],
    "dhcp_leases": []
}
state_lock = threading.Lock()

# --- Worker Latar Belakang ---
def poll_router_data():
    """Thread yang berjalan di latar belakang untuk mengambil data dari MikroTik secara berkala."""
    global state
    while True:
        try:
            with state_lock:
                state["status"] = "Menyambungkan..."
            
            api = librouteros.connect(
                host=R_CONF.get("host"),
                username=R_CONF.get("username"),
                password=R_CONF.get("password"),
                port=R_CONF.get("port", 8728),
                plaintext_login=True
            )

            resource_info = list(api(cmd="/system/resource/print"))[0]
            interfaces_list = list(api(cmd="/interface/print"))
            dhcp_leases_list = list(api(cmd="/ip/dhcp-server/lease/print"))

            with state_lock:
                state["status"] = "Tersambung"
                state["error_message"] = None
                state["router_info"] = resource_info
                state["interfaces"] = interfaces_list
                state["dhcp_leases"] = dhcp_leases_list
                state["last_update"] = datetime.now(timezone.utc).isoformat()

            api.close()

        except (ConnectionClosed, TrapError, OSError) as e:
            with state_lock:
                state["status"] = "Koneksi Gagal"
                state["error_message"] = str(e)
                state["last_update"] = datetime.now(timezone.utc).isoformat()
        
        except Exception as e:
            with state_lock:
                state["status"] = "Error Tak Terduga"
                state["error_message"] = str(e)
                state["last_update"] = datetime.now(timezone.utc).isoformat()
        
        time.sleep(POLL_INTERVAL)

# --- Aplikasi Flask ---
app = Flask(__name__)

HTML_TEMPLATE = '''
<!DOCTYPE html>
<html lang="id">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>MikroTik Monitor</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; background-color: #f0f2f5; color: #1c1e21; margin: 0; padding: 1rem; }
        .container { max-width: 1200px; margin: auto; }
        .header { display: flex; justify-content: space-between; align-items: center; padding: 1rem; background-color: white; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.12); }
        .status { padding: 0.5rem 1rem; border-radius: 1rem; color: white; font-weight: 500; }
        .status.connected { background-color: #42b72a; }
        .status.connecting { background-color: #ffc107; }
        .status.error { background-color: #f02849; }
        .card { background-color: white; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.12); margin-top: 1rem; padding: 1.5rem; }
        h1, h2 { color: #1c1e21; border-bottom: 1px solid #ddd; padding-bottom: 0.5rem; }
        table { width: 100%; border-collapse: collapse; margin-top: 1rem; }
        th, td { padding: 0.75rem; text-align: left; border-bottom: 1px solid #e9ebee; }
        th { font-weight: 600; }
        tbody tr:hover { background-color: #f0f2f5; }
        .error-box { color: #f02849; background-color: #ffebe6; border: 1px solid #f02849; padding: 1rem; border-radius: 8px; margin-top: 1rem; white-space: pre-wrap; }
        .footer { text-align: center; margin-top: 2rem; color: #606770; font-size: 0.875rem; }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>MikroTik Monitor</h1>
            <div>
                <div id="status-indicator" class="status connecting">Memuat...</div>
            </div>
        </div>
        
        <div id="error-container" style="display: none;"></div>

        <div class="card">
            <h2>Router Info</h2>
            <p><strong>Model:</strong> <span id="router-model">...</span></p>
            <p><strong>Uptime:</strong> <span id="router-uptime">...</span></p>
            <p><strong>CPU Load:</strong> <span id="router-cpu">...</span>%</p>
            <p><strong>Free Memory:</strong> <span id="router-memory">...</span></p>
            <p><strong>Last Update:</strong> <span id="last-update">...</span></p>
        </div>

        <div class="card">
            <h2>Interfaces</h2>
            <table id="interfaces-table">
                <thead><tr><th>Name</th><th>Type</th><th>RX Rate</th><th>TX Rate</th></tr></thead>
                <tbody><tr><td colspan="4">Memuat...</td></tr></tbody>
            </table>
        </div>

        <div class="card">
            <h2>DHCP Leases</h2>
            <table id="leases-table">
                <thead><tr><th>Host Name</th><th>IP Address</th><th>MAC Address</th><th>Status</th></tr></thead>
                <tbody><tr><td colspan="4">Memuat...</td></tr></tbody>
            </table>
        </div>
        
        <div class="footer">@MikroTik</div>
    </div>

    <script>
        // --- Ikon SVG ---
        const eyeIcon = `<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" viewBox="0 0 16 16"><path d="M10.5 8a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0z"/><path d="M0 8s3-5.5 8-5.5S16 8 16 8s-3 5.5-8 5.5S0 8 0 8zm8 3.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z"/></svg>`;
        const eyeSlashIcon = `<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" viewBox="0 0 16 16"><path d="m10.79 12.912-1.614-1.615a3.5 3.5 0 0 1-4.474-4.474l-2.06-2.06C.938 6.278 0 8 0 8s3 5.5 8 5.5a7.029 7.029 0 0 0 2.79-.588zM5.21 3.088A7.028 7.028 0 0 1 8 2.5c5 0 8 5.5 8 5.5s-.939 1.721-2.641 3.238l-2.062-2.062a3.5 3.5 0 0 0-4.474-4.474L5.21 3.089z"/><path d="M5.525 7.646a2.5 2.5 0 0 0 2.829 2.829l-2.83-2.829zm4.95.708-2.829-2.83a2.5 2.5 0 0 1 2.829 2.829zm3.171 6-12-12 .708-.708 12 12-.708.708z"/></svg>`;

        // --- Variabel untuk menyimpan data rate ---
        let lastInterfaceData = {};

        // --- Fungsi Bantuan ---
        function formatBytes(bytes, decimals = 2) {
            if (bytes === 0) return '0 Bytes';
            const k = 1024;
            const dm = decimals < 0 ? 0 : decimals;
            const sizes = ['Bytes', 'KB', 'MB', 'GB', 'TB'];
            const i = Math.floor(Math.log(bytes) / Math.log(k));
            return parseFloat((bytes / Math.pow(k, i)).toFixed(dm)) + ' ' + sizes[i];
        }

        function formatUptime(uptimeStr) {
            if (!uptimeStr) return '...';
            const match = uptimeStr.match(/(\d+)([wdhms])/g);
            if (!match) return uptimeStr;
            let totalSeconds = 0;
            match.forEach(part => {
                const value = parseInt(part.slice(0, -1));
                const unit = part.slice(-1);
                if (unit === 'w') totalSeconds += value * 604800;
                if (unit === 'd') totalSeconds += value * 86400;
                if (unit === 'h') totalSeconds += value * 3600;
                if (unit === 'm') totalSeconds += value * 60;
                if (unit === 's') totalSeconds += value;
            });
            const d = Math.floor(totalSeconds / 86400);
            const h = Math.floor((totalSeconds % 86400) / 3600);
            const m = Math.floor((totalSeconds % 3600) / 60);
            return `${d}d ${h}h ${m}m`;
        }

        // --- Fungsi Utama untuk Update UI ---
        async function updateUI() {
            try {
                const response = await fetch('/api/data');
                if (!response.ok) {
                    throw new Error(`Gagal mengambil data: ${response.statusText}`);
                }
                const data = await response.json();

                // Update status indicator
                const statusIndicator = document.getElementById('status-indicator');
                statusIndicator.textContent = data.status;
                statusIndicator.className = 'status ' + (data.status === 'Tersambung' ? 'connected' : (data.status === 'Menyambungkan...' ? 'connecting' : 'error'));

                // Tampilkan pesan error jika ada
                const errorContainer = document.getElementById('error-container');
                if (data.status.toLowerCase().includes('error') || data.status.toLowerCase().includes('gagal')) {
                    errorContainer.innerHTML = `<div class="error-box"><strong>Error:</strong> ${data.error_message}</div>`;
                    errorContainer.style.display = 'block';
                } else {
                    errorContainer.style.display = 'none';
                }

                // Update info router
                document.getElementById('router-model').textContent = data.router_info?.['board-name'] || '...';
                document.getElementById('router-uptime').textContent = formatUptime(data.router_info?.uptime);
                document.getElementById('router-cpu').textContent = data.router_info?.['cpu-load'] || '...';
                document.getElementById('router-memory').textContent = formatBytes(data.router_info?.['free-memory'] || 0);
                if(data.last_update) {
                    document.getElementById('last-update').textContent = new Date(data.last_update).toLocaleString('id-ID');
                }

                // Update tabel interfaces
                const interfacesTbody = document.querySelector('#interfaces-table tbody');
                interfacesTbody.innerHTML = '';
                if (data.interfaces && data.interfaces.length > 0) {
                    data.interfaces.forEach(iface => {
                        const now = Date.now();
                        const last = lastInterfaceData[iface.name] || { time: now, rx: iface['rx-byte'], tx: iface['tx-byte'] };
                        const timeDiff = (now - last.time) / 1000; // detik

                        const rxRate = timeDiff > 0 ? (iface['rx-byte'] - last.rx) / timeDiff : 0;
                        const txRate = timeDiff > 0 ? (iface['tx-byte'] - last.tx) / timeDiff : 0;
                        
                        lastInterfaceData[iface.name] = { time: now, rx: iface['rx-byte'], tx: iface['tx-byte'] };

                        const row = `<tr>
                            <td>${iface.name}</td>
                            <td>${iface.type}</td>
                            <td>${formatBytes(rxRate)}/s</td>
                            <td>${formatBytes(txRate)}/s</td>
                        </tr>`;
                        interfacesTbody.innerHTML += row;
                    });
                } else {
                    interfacesTbody.innerHTML = '<tr><td colspan="4">Tidak ada data interface.</td></tr>';
                }

                // Update tabel DHCP leases
                const leasesTbody = document.querySelector('#leases-table tbody');
                const preservedState = new Map();
                leasesTbody.querySelectorAll('tr[data-mac]').forEach(row => {
                    preservedState.set(row.dataset.mac, row.querySelector('.mac-toggle').innerHTML === eyeIcon);
                });
                leasesTbody.innerHTML = '';

                if (data.dhcp_leases && data.dhcp_leases.length > 0) {
                    const statusOrder = { 'bound': 1, 'waiting': 2 };
                    const sortedLeases = data.dhcp_leases.sort((a, b) => {
                        const statusA = statusOrder[a.status] || 99;
                        const statusB = statusOrder[b.status] || 99;
                        return statusA - statusB;
                    });

                    sortedLeases.forEach(lease => {
                        const mac = lease['mac-address'];
                        const isVisible = preservedState.get(mac) || false;

                        let bgColor = '';
                        if (lease.status === 'bound') bgColor = 'style="background-color: #d4edda;"';
                        else if (lease.status === 'waiting') bgColor = 'style="background-color: #f8d7da;"';

                        const row = `
                        <tr ${bgColor} data-mac="${mac}">
                            <td>${lease['host-name'] || 'N/A'}</td>
                            <td>${lease.address}</td>
                            <td style="display: flex; align-items: center; gap: 8px;">
                                <button class="mac-toggle" style="background: none; border: none; cursor: pointer; padding: 0; display: inline-flex; align-items: center;">
                                    ${isVisible ? eyeIcon : eyeSlashIcon}
                                </button>
                                <span class="mac-text" style="display: ${isVisible ? 'inline' : 'none'};">${mac}</span>
                                <span class="mac-text-masked" style="display: ${isVisible ? 'none' : 'inline'};">xx:xx:xx:xx:xx:xx</span>
                            </td>
                            <td>${lease.status}</td>
                        </tr>`;
                        leasesTbody.innerHTML += row;
                    });
                } else {
                    leasesTbody.innerHTML = '<tr><td colspan="4">Tidak ada data DHCP lease.</td></tr>';
                }

            } catch (error) {
                console.error("Gagal mengupdate UI:", error);
                const statusIndicator = document.getElementById('status-indicator');
                statusIndicator.textContent = 'Error UI';
                statusIndicator.className = 'status error';
                const errorContainer = document.getElementById('error-container');
                errorContainer.innerHTML = `<div class="error-box"><strong>Gagal memuat data:</strong> ${error.message}</div>`;
                errorContainer.style.display = 'block';
            }
        }

        // --- Inisialisasi ---
        document.addEventListener('DOMContentLoaded', () => {
            const leasesTbody = document.querySelector('#leases-table tbody');
            leasesTbody.addEventListener('click', function(e) {
                const toggleButton = e.target.closest('.mac-toggle');
                if (toggleButton) {
                    const cell = toggleButton.parentElement;
                    const realMac = cell.querySelector('.mac-text');
                    const maskedMac = cell.querySelector('.mac-text-masked');
                    const isVisible = realMac.style.display === 'inline';

                    realMac.style.display = isVisible ? 'none' : 'inline';
                    maskedMac.style.display = isVisible ? 'inline' : 'none';
                    toggleButton.innerHTML = isVisible ? eyeSlashIcon : eyeIcon;
                }
            });

            updateUI(); // Panggil pertama kali
            setInterval(updateUI, {{ poll_interval_ms }}); // Panggil secara berkala
        });
    </script>
</body>
</html>
'''

@app.route("/")
def index():
    """Menyajikan halaman HTML utama."""
    # FIX: Melewatkan interval polling ke template dengan benar
    poll_interval_ms = POLL_INTERVAL * 1000
    return render_template_string(HTML_TEMPLATE, poll_interval_ms=poll_interval_ms)

@app.route("/api/data")
def api_data():
    """Endpoint API untuk memberikan semua data ke frontend."""
    with state_lock:
        return jsonify(state)

if __name__ == "__main__":
    # Hapus logging yang tidak perlu lagi dari versi sebelumnya
    print("Memulai thread background untuk polling data router...")
    poll_thread = threading.Thread(target=poll_router_data, daemon=True)
    poll_thread.start()
    
    print(f"Server Flask berjalan di http://0.0.0.0:5000")
    print("Silakan buka browser Anda untuk melihat monitor.")
    app.run(host="0.0.0.0", port=5000, debug=False)
