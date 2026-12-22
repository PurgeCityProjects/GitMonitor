# Git Monitor phone access

The optional companion shows the same selected runners, compact tags, full verified job names, exact GitHub job links, elapsed time when supplied by GitHub, and observed completion events. It never invokes GitHub separately. Phone access is off by default. The desktop must remain running; closed-app push notifications and remote access are not supported.

1. Right-click the desktop monitor and select Phone access. Confirm you want to enable local private Wi-Fi access. Reopen the menu item after the local listener starts.
2. Copy **only phone-ca.cer**, using a trusted transfer such as USB. Import it as a CA certificate on your phone. Never transfer the server key. The displayed SHA-256 fingerprint identifies this local CA. This is a local certificate, not a public code-signing certificate.
3. Connect the phone to the same private network and open the exact HTTPS address displayed in Phone access. Do not bypass certificate warnings. Click Start 2-minute pairing on the desktop. Enter the active code on the phone before it expires. Closing the desktop pairing window, successful pairing or expiry closes the pairing session. Reopen pairing deliberately to replace a phone.
4. Use the browser's Install app or Add to Home screen action. The remembered phone remains paired after normal desktop restarts at the same address. A new pairing replaces the previous phone.
5. Select Forget paired phone on the desktop or Disconnect on the phone to revoke access. Disable phone access from the right-click menu to stop the listener. Remove the CA from the phone when retiring this companion.

If the address changes, use the new CA and pair again. Do not forward ports or expose the companion to the internet. Only a single private IPv4 network with a default gateway is supported. If a firewall blocks it, allow the exact local port (8765) only on the private network. No firewall or system trust-store changes are made automatically. Stale/unreachable data is shown as unknown. Private status is not cached by the offline app shell.

The listener checks that the current Windows user owns the certificate and trust directories, that the private directory boundary does not inherit broader access, and that files grant access only to that user and SYSTEM. If protection cannot be verified, phone access refuses to start. Do not loosen the ACL to work around an error. Import only the public CA certificate from your own trusted desktop; remove it from the phone when no longer needed.

New private directories are created atomically with an explicit protected Windows access-control list and the current user's ownership, granting access only to the current user and SYSTEM. Freshly generated key/trust files inherit this protection and acquire current-user ownership if necessary. Existing data is never silently re-owned or granted broader access; verification remains mandatory and fails closed.
