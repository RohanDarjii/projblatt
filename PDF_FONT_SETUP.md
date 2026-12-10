# PDF fonts on Debian

The PDF font selector uses the registry in `projectsheets/pdf_fonts.py`. Font
availability is detected with Fontconfig and cached by each application worker
for up to five minutes. Install fonts and refresh Fontconfig before restarting
Gunicorn so the page can report the actual selected family or fallback.

## Debian 13 open-source fonts

Package candidates were checked against Debian 13 (trixie). Install Fontconfig,
the core fallback families, and the optional families available in the Debian
repositories:

```bash
sudo apt update
sudo apt install \
  fontconfig \
  fonts-liberation \
  fonts-liberation-sans-narrow \
  fonts-dejavu \
  fonts-crosextra-carlito \
  fonts-crosextra-caladea \
  fonts-noto-core \
  fonts-noto-mono \
  fonts-roboto \
  fonts-open-sans \
  fonts-lato \
  fonts-inter \
  fonts-montserrat \
  fonts-adobe-sourcesans3 \
  fonts-ebgaramond \
  fonts-texgyre \
  python3-pyphen
```

`fonts-poppins` and `fonts-ubuntu` do not have candidates in the checked Debian
13 repositories; Merriweather and Roboto Mono are also not provided as
standalone packages there. If these exact families are needed, install
appropriately licensed local font files in `/usr/local/share/fonts/<family>/`.
Otherwise the registry uses its configured fallback stack. Pyphen is already
a WeasyPrint dependency in this project; `python3-pyphen` is only needed for
system-Python installations outside the project virtual environment.

## Aptos installation

Obtain Aptos only from Microsoft's official download page:

<https://www.microsoft.com/en-us/download/details.aspx?id=106087>

Before installing or embedding files, review the download's license/EULA and
confirm that the intended server use and PDF embedding are permitted. Do not
commit or redistribute the font files unless the license explicitly allows it.

From an administrator workstation, upload the appropriately licensed TTF/OTF
files to a temporary directory on the Debian server (substitute the actual
account, host, and local download path):

```bash
ssh deploy-user@server 'mkdir -p /tmp/aptos-fonts'
scp /path/to/licensed/aptos-files/*.ttf deploy-user@server:/tmp/aptos-fonts/
scp /path/to/licensed/aptos-files/*.otf deploy-user@server:/tmp/aptos-fonts/
```

Then install the uploaded files on the server:

```bash
sudo mkdir -p /usr/local/share/fonts/aptos
sudo install -m 0644 /tmp/aptos-fonts/*.ttf /usr/local/share/fonts/aptos/
sudo install -m 0644 /tmp/aptos-fonts/*.otf /usr/local/share/fonts/aptos/
sudo chown -R root:root /usr/local/share/fonts/aptos
sudo find /usr/local/share/fonts/aptos -type f -exec chmod 0644 {} \;
sudo fc-cache -f -v
```

If only one file type was uploaded, omit the corresponding `install` line. The
application does not download proprietary fonts.

Verify the installed families and styles:

```bash
fc-list : family style | grep -i aptos
fc-match "Aptos"
fc-match "Aptos Display"
fc-match "Aptos Narrow"
fc-match -f '%{family}: %{style}\n' "Aptos:style=Regular"
fc-match -f '%{family}: %{style}\n' "Aptos:style=Bold"
fc-match -f '%{family}: %{style}\n' "Aptos:style=Italic"
fc-match "Arial"
fc-match "Times New Roman"
fc-match "Calibri"
fc-list : family | sort -u
fc-list : family style | sort -u
```

`fc-match` can return a fallback when a requested face is absent. Check the
returned family and style rather than assuming that a successful command means
the requested font is installed. The project detail selector reports the
detected exact family, actual fallback, and available weight/style metadata.

After installing fonts, refresh the Fontconfig cache and restart the existing
Gunicorn service to refresh worker caches immediately. Find the configured
service name first; it may differ between deployments:

```bash
sudo fc-cache -f -v
systemctl list-units --type=service --all | grep -i gunicorn
sudo systemctl restart <configured-gunicorn-service>
```

The registry cache also expires automatically after five minutes. No database
migration or project-data update is required.
