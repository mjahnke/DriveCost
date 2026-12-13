# Betrieb auf jahnke.com.de

Die Anwendung läuft im Docker-Container mit UID/GID 1000:1000 (Host-Benutzer `marcel`). Docker und Nginx werden als Systemdienste verwaltet. Der Backend-Port ist ausschließlich an `127.0.0.1:18080` gebunden. Docker startet den Container nach einem Serverneustart automatisch.

## Adresse und DNS

Öffentliche Adresse: https://drivecost.jahnke.com.de

Bei STRATO muss der A-Record `drivecost` auf `94.199.214.209` zeigen. Ein optionaler AAAA-Record muss auf `2a0a:51c0::342` zeigen; andernfalls keinen AAAA-Record setzen.

Solange DNS fehlt, prüft `drivecost-https.timer` stündlich die Voraussetzung. Danach bezieht der Server ein eigenes Let's-Encrypt-Zertifikat, aktiviert den vorbereiteten Nginx-Proxy und deaktiviert diesen Einrichtungstimer. Sofortige Prüfung nach einer DNS-Änderung: `sudo systemctl start drivecost-https.service`. Status: `sudo journalctl -u drivecost-https.service -n 30`. Die spätere Zertifikatserneuerung übernimmt der vorhandene `certbot.timer` mit Nginx-Reload-Hook.

## Anmeldung und Daten

Die vorhandenen Zugangsdaten in `/home/marcel/DriveCost/.env` bleiben erhalten. Web-Benutzer: `admin`. Die Datei ist nur für ihren Besitzer lesbar. Datenbank und Belege liegen in `/home/marcel/DriveCost/data`, ebenfalls im Besitz von `marcel`.

## Verwaltung

Alle folgenden Befehle im Verzeichnis `/home/marcel/DriveCost` ausführen. Für dieses Deployment ausschließlich `compose.production.yaml` verwenden; die ursprüngliche Compose-Datei würde einen zusätzlichen Caddy auf bereits belegten Ports starten.

Status: `sudo docker-compose -f compose.production.yaml ps`

Logs: `sudo docker-compose -f compose.production.yaml logs --tail=100`

Update nach Aktualisierung des Quellcodes: `sudo docker-compose -f compose.production.yaml up -d --build`

Vor Updates Daten sichern: Dienst mit `sudo docker-compose -f compose.production.yaml stop` stoppen, als `marcel` mit `umask 077; tar czf "$HOME/drivecost-backup-$(date +%Y%m%d-%H%M%S).tar.gz" data .env` sichern und mit `sudo docker-compose -f compose.production.yaml start` wieder starten. Backups enthalten Zugangsdaten und sind vertraulich aufzubewahren.

Nginx-Konfiguration: `/etc/nginx/sites-available/drivecost.jahnke.com.de`. HTTPS-Vorlage: `/usr/local/lib/drivecost/drivecost-tls.nginx`. Einrichtungsskript: `/usr/local/sbin/drivecost-enable-https`.
