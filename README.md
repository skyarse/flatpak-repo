# Skyarse Apps

Подключите один источник Flatpak для установки и обновления стабильных приложений Skyarse на Linux x86_64.

## Установка

После первой публикации откройте [Skyarse.flatpakrepo](https://skyarse.github.io/flatpak-repo/Skyarse.flatpakrepo) в Discover и подтвердите добавление источника. Выберите нужное приложение (Archive Scout, Battery Life, Planlet, Sortbox или WorkStash) из Skyarse Apps. Для сред выполнения GNOME 50, Freedesktop 25.08 и KDE 6.11 нужен Flathub. Для Archive Scout требуется Flatpak 1.17 или новее.

Для установки через терминал выполните

```sh
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak remote-add --user --if-not-exists skyarse https://skyarse.github.io/flatpak-repo/Skyarse.flatpakrepo
flatpak install --user skyarse io.github.skyarse.ArchiveSearch//stable
flatpak install --user skyarse io.github.skyarse.BatteryLife//stable
flatpak install --user skyarse io.github.skyarse.Planlet//stable
flatpak install --user skyarse io.github.skyarse.WorkStash//stable
flatpak install --user skyarse net.skyarse.DownloadsTriage//stable
```

Обновления доступны в Discover и через `flatpak update`. Установка из отдельного файла не переключается на новый источник автоматически. Проверить источник ранее установленного приложения можно командой `flatpak info --show-origin io.github.skyarse.ArchiveSearch//stable`. Для уже установленной пользовательской версии stable после подключения источника выполните `flatpak install --user --reinstall skyarse io.github.skyarse.ArchiveSearch//stable`. Данные приложения удалять не нужно. Тестовая ветка dev сохраняется отдельно.

## Проверка и публикация

Открытый ключ хранится в [signing-key.asc](signing-key.asc). Отпечаток — `A6E7 DD30 0090 3730 0E37  3F0D 660E 5FEA 9B7F C9B6`. У каждого приложения своя лицензия: [Archive Scout](https://github.com/skyarse/Archive-Scout) — GPL-3.0-only, [Battery Life](https://github.com/skyarse/Battery-Life) — AGPL-3.0-only, [Planlet](https://github.com/skyarse/Planlet) — GPL-3.0-or-later, [Sortbox](https://github.com/skyarse/Disassembly-downloads) — GPL-3.0-only, [WorkStash](https://github.com/skyarse/WorkStash) — GPL-3.0-only.

Для добавления приложения укажите его ID, имя, проект в аккаунте skyarse и шаблон файла в `apps.json`. Публичный стабильный релиз с тегом `vX.Y.Z` должен содержать пакет x86_64 для ветки stable и файл `SHA256SUMS`. Нужны данные AppStream с описанием и иконками 64 и 128 пикселей. Для исходного Archive Scout 0.1.0 описание каталога привязано к контрольной сумме пакета.

Проверка новых версий запланирована каждый час на 17-й минуте по UTC. Для внеочередной публикации выберите **Actions → Skyarse Apps → Run workflow → main**. Если GitHub отключил расписание из-за неактивности, включите workflow заново. При ошибке проверки предыдущий каталог остаётся доступен. Порог предупреждения о размере сайта составляет 800 МБ, публикация останавливается при 950 МБ.
