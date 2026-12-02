&#x20;

\# 🚀 PAYA VPN MANAGER ULTRA



\### Next-Generation VPN Management Platform



<p align="center">

&#x20; <strong>A powerful, modern and secure VPN management dashboard for Linux VPS.</strong>

</p>



<p align="center">

&#x20; <img src="https://img.shields.io/badge/PAYA-VPN%20MANAGER-7C3AED?style=for-the-badge" />

&#x20; <img src="https://img.shields.io/badge/Platform-Ubuntu-orange?style=for-the-badge\&logo=ubuntu" />

&#x20; <img src="https://img.shields.io/badge/Python-3.10%2B-blue?style=for-the-badge\&logo=python" />

&#x20; <img src="https://img.shields.io/badge/Engine-sing--box-00A67D?style=for-the-badge" />

</p>



\---



\## 🌌 About



\*\*PAYA VPN MANAGER ULTRA\*\* is a web-based VPN management panel designed to help administrators manage VPN accounts and server settings through a clean and modern dashboard.



The platform is designed for Linux VPS servers and can integrate with an existing sing-box installation.



No need to run the management panel on your personal Windows computer. Install it directly on your VPS and access it through your server's public IP address.



\## ✨ Features



| Feature | Description |

|---|---|

| 🎨 Modern Dashboard | Clean and responsive interface |

| 👤 User Management | Create and remove VPN users |

| 🔗 VLESS Links | Generate client connection links |

| ⚙️ sing-box Integration | Manage an existing sing-box configuration |

| 📊 Server Monitoring | View server resource information |

| 🔐 Admin Login | Protected administration dashboard |

| 💾 SQLite Database | Lightweight local database |

| 📦 Backup | Backup VPN configuration |

| 🔄 Service Restart | Restart sing-box from the panel |

| 🌐 VPS Deployment | Runs directly on a Linux VPS |



\## 🖥️ Requirements



\- Ubuntu 24.04 / 26.04

\- Root access or sudo privileges

\- Python 3.10+

\- Existing sing-box installation

\- Public VPS IP address

\- Open TCP port for the dashboard



\## 📁 Project Structure



```text

PAYA-VPN-MANAGER-ULTRA/

│

├── app.py

├── app.js

├── index.html

├── style.css

├── install.sh

├── database.sql

├── requirements.txt

│

├── data/

├── backups/

└── README.md

```



\## ⚡ Installation



\### 1. Update VPS



```bash

apt update \&\& apt upgrade -y

```



\### 2. Install required packages



```bash

apt install -y curl wget unzip python3 python3-venv python3-pip

```



\### 3. Download the project



Replace `YOUR\_USERNAME` and `YOUR\_REPOSITORY` with your GitHub details.



```bash

cd /opt

curl -fL "https://github.com/YOUR\_USERNAME/YOUR\_REPOSITORY/archive/refs/heads/main.zip" -o paya-vpn-manager.zip

```



\### 4. Extract files



```bash

unzip -o paya-vpn-manager.zip

```



\### 5. Enter the project directory



```bash

cd /opt/YOUR\_REPOSITORY-main

```



\### 6. Run the installer



```bash

chmod +x install.sh

./install.sh

```



Follow the installation prompts.



\## 🌐 Access Dashboard



After successful installation, open your browser:



```text

http://YOUR\_SERVER\_IP:YOUR\_PANEL\_PORT/YOUR\_PANEL\_PATH/

```



Example:



```text

http://65.109.213.117:8080/paya/

```



Use the administrator credentials configured during installation.



> For production use, configure HTTPS before entering your administrator password over a public network.



\## ⚙️ Technology Stack



\- \*\*Backend:\*\* Python + Flask

\- \*\*Frontend:\*\* HTML5 + CSS3 + JavaScript

\- \*\*Database:\*\* SQLite

\- \*\*VPN Engine:\*\* sing-box

\- \*\*Server:\*\* Ubuntu Linux

\- \*\*Application Server:\*\* Gunicorn



\## 🔒 Security



PAYA VPN MANAGER ULTRA is designed with administrative access protection in mind.



Recommended security practices:



\- Use a strong administrator password.

\- Restrict dashboard access to trusted IP addresses.

\- Enable HTTPS with a valid TLS certificate.

\- Keep Ubuntu and sing-box updated.

\- Back up your configuration before making changes.

\- Never share your private keys or administrator credentials.



\## 🛠️ Troubleshooting



\### Check panel status



```bash

systemctl status paya-vpn-manager

```



\### Restart panel



```bash

systemctl restart paya-vpn-manager

```



\### View panel logs



```bash

journalctl -u paya-vpn-manager -n 100 --no-pager

```



\### Check sing-box status



```bash

systemctl status sing-box

```



\### Check sing-box configuration



```bash

sing-box check -c /etc/sing-box/config.json

```



\## 🗺️ Roadmap



\- \[x] Web dashboard foundation

\- \[x] Administrator authentication

\- \[x] SQLite database

\- \[x] VLESS user management foundation

\- \[x] sing-box integration foundation

\- \[ ] Real traffic accounting and quota enforcement

\- \[ ] Automatic expiration enforcement

\- \[ ] Multi-protocol management

\- \[ ] Multi-administrator support

\- \[ ] Advanced analytics

\- \[ ] Mobile application



\## ⚠️ Important Notes



\- User expiration and traffic limits must be enforced by an additional implementation; storing these values alone does not enforce them.

\- The panel must be tested with your actual sing-box configuration.

\- Existing VPN users not created through the panel may not appear in its database.

\- Do not expose the administration port publicly without appropriate security controls.



\## 👨‍💻 Developer



\*\*PAYA Development\*\*



Project: PAYA VPN MANAGER ULTRA



Version: 1.0.0



Platform: Linux VPS



Engine: sing-box



\---



<p align="center">

&#x20; <strong>BUILT WITH ❤️ BY PAYA</strong>

&#x20; <br/>

&#x20; <sub>Powerful. Modern. Secure.</sub>

</p>



