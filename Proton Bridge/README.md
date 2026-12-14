<p align="center">
  <img src="https://raw.githubusercontent.com/HyperCriSiS/Home-Assistant-Apps/main/Proton%20Bridge/icon.png" alt="Proton Bridge" width="128">
</p>

# Proton Bridge

**Proton Mail over IMAP and SMTP for Home Assistant, on amd64 and aarch64.**

[![Validate Proton Bridge](https://github.com/HyperCriSiS/Home-Assistant-Apps/actions/workflows/validate-proton-bridge.yml/badge.svg?branch=main)](https://github.com/HyperCriSiS/Home-Assistant-Apps/actions/workflows/validate-proton-bridge.yml)
[![Proton Mail Bridge version](https://img.shields.io/badge/Proton%20Mail%20Bridge-3.27.2-6D4AFF)](https://github.com/ProtonMail/proton-bridge/releases/tag/v3.27.2)
![Architecture amd64](https://img.shields.io/badge/amd64-supported-success)
![Architecture aarch64](https://img.shields.io/badge/aarch64-supported-success)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-App-41BDF5?logo=homeassistant&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-blue)

This Home Assistant App runs [Proton Mail Bridge](https://proton.me/mail/bridge), Proton's own program that decrypts your Proton Mail locally and offers it over IMAP and SMTP. Home Assistant's IMAP integration can then read your mail and automations can send mail through your Proton address. Sign-in, two-factor codes and the mailbox details are handled in a page in the Home Assistant sidebar.

> [!IMPORTANT]
> Home Assistant Apps require **Home Assistant OS** or a **Supervised** installation. Older Home Assistant versions may still use the term **Add-ons** instead of **Apps**.

> [!IMPORTANT]
> Proton Mail Bridge requires a paid Proton Mail plan. This App is not affiliated with or endorsed by Proton AG.

## 📦 Installation

### Stable

[![Add stable repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FHyperCriSiS%2FHome-Assistant-Apps)

```text
https://github.com/HyperCriSiS/Home-Assistant-Apps
```

1. Add the stable repository using the button above.
2. Install **Proton Bridge** from the App store.
3. Start the App and open **Proton Bridge** in the sidebar.

### Development testing

To test the current `dev-proton-bridge` candidate before it is promoted to `main`, add the shared generated
development store:

[![Add development repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FHyperCriSiS%2FHome-Assistant-Apps%23dev-store)

```text
https://github.com/HyperCriSiS/Home-Assistant-Apps#dev-store
```

The development App is shown as **Proton Bridge (Dev)** under
**HyperCriSiS Apps (Dev)**, so it can be distinguished from the stable App at a glance.

> [!WARNING]
> Development builds may contain breaking changes. Create a Home Assistant backup before
> testing a development update.

## 🚀 First start

1. Open **Proton Bridge** in the sidebar and choose **Add account**.
2. Sign in with your Proton address and password, then enter the code from your authenticator app if asked.
3. Wait until the first synchronization is finished; the page shows the progress.
4. Open **Mailbox details** to see the username and the password that Bridge generated for mail clients.

Accounts that only allow a security key (FIDO2) cannot sign in, because Bridge needs its desktop app for that. Add an authenticator app to the account first.

## 📬 Use with Home Assistant

Add the **IMAP** integration under **Settings → Devices & services** with the values from the **Connection** section of the page:

| Field | Value |
| --- | --- |
| Server | the host shown on the page, for example `83d84113-proton-bridge` |
| Port | `9143` |
| Username | the address shown under **Mailbox details** |
| Password | the password shown under **Mailbox details**, not your Proton password |
| Verify SSL certificate | off |

IMAP and SMTP use SSL only. For sending mail, the SMTP notify integration uses port `9025` with encryption `tls` and the same username and password.

## 📱 Use with email clients

Thunderbird, Outlook, Apple Mail and other email clients in your network connect to the IP address of Home Assistant, shown under **Email clients** on the page:

| Field | IMAP (incoming) | SMTP (outgoing) |
| --- | --- | --- |
| Server | the IP address of Home Assistant | same |
| Port | `9143` | `9025` |
| Encryption | SSL/TLS, not STARTTLS | SSL/TLS, not STARTTLS |
| Username and password | from **Mailbox details** | same |

The client warns about the certificate on the first connection. That is expected: Bridge signs its own certificate, so no client can verify it, and the connection is still encrypted. Accept it once for IMAP and once for SMTP. The steps per client are in [DOCS.md](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/Proton%20Bridge/DOCS.md#-connection-settings).

## ✨ Features

- Proton's official Bridge release on amd64; on aarch64 the same release built from Proton's source.
- Sign-in with password, two-factor code, mailbox password and human verification in the sidebar page.
- Several accounts, combined or split address mode, synchronization progress and storage use per account.
- IMAP and SMTP with SSL for email clients in your network and for Home Assistant.
- No telemetry, no self-update: Home Assistant updates the App.

## ⚙️ Configuration

The App has no options. Everything is set in the sidebar page. Ports and their purpose are described in [DOCS.md](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/Proton%20Bridge/DOCS.md), which Home Assistant also shows in the **Documentation** tab.

## 💾 Data and backups

Bridge's vault with the account sessions and the local keychain that protects it are stored in the App data and included in Home Assistant backups. The App uses **cold backups**: Home Assistant stops Bridge briefly while they are copied. The message store, which grows with the mailbox, stays in the App data but out of backups; after a restore, Bridge downloads the mailbox again. Caches, logs and files Bridge rewrites at every start are left out as well.

## 🩺 Troubleshooting

- Review the App logs under **Settings → Apps → Proton Bridge → Logs**.
- If the IMAP integration reports a wrong password, copy the password from **Mailbox details** again; it is not your Proton password.
- If the IMAP integration cannot connect, check that certificate verification is off.
- If an email client cannot connect, check that it uses SSL/TLS and not STARTTLS, and accept the certificate warning.
- If an account shows **Signed out**, choose **Sign in** next to it.

## 💬 Support

For App-specific issues, use the [issue tracker](https://github.com/HyperCriSiS/Home-Assistant-Apps/issues). For Bridge itself, see [Proton's Bridge support](https://proton.me/support/bridge).

## 📄 License

This App packaging is licensed under the MIT License. Proton Mail Bridge and the other packaged components keep their own licenses, listed in [NOTICE.md](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/Proton%20Bridge/NOTICE.md).
