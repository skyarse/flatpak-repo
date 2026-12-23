#!/usr/bin/env bash
set -euo pipefail

export GNUPGHOME
GNUPGHOME=$(mktemp -d)
cleanup() {
  gpgconf --kill gpg-agent
  rm -r -- "$GNUPGHOME"
}
trap cleanup EXIT
printf 'allow-preset-passphrase\n' > "$GNUPGHOME/gpg-agent.conf"
key_material=$FLATPAK_GPG_PRIVATE_KEY
passphrase=$FLATPAK_GPG_PASSPHRASE
unset FLATPAK_GPG_PRIVATE_KEY FLATPAK_GPG_PASSPHRASE
printf '%s\n' "$key_material" | gpg --batch --import
unset key_material
fingerprint=$(gpg --batch --with-colons --show-keys signing-key.asc | awk -F: '$1=="fpr" && !n++ {print $10}')
grip=$(gpg --batch --with-colons --with-keygrip --list-secret-keys "$fingerprint" | awk -F: '$1=="grp" && !n++ {print $10}')
test -n "$grip"
printf '%s\n' "$passphrase" | "$(gpgconf --list-dirs libexecdir)/gpg-preset-passphrase" --preset "$grip"
unset passphrase

repo=site/repo
ostree --repo="$repo" refs > work/refs
while read -r ref; do
  ostree --repo="$repo" gpg-sign --gpg-homedir="$GNUPGHOME" "$ref" "$fingerprint"
done < work/refs
flatpak build-update-repo --no-update-appstream --title='Skyarse Apps' \
  --homepage='https://skyarse.github.io/flatpak-repo/' --default-branch=stable \
  --gpg-homedir="$GNUPGHOME" --gpg-sign="$fingerprint" "$repo"
