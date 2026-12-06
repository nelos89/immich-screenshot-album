# immich-screenshot-album

Keep screenshots out of your [Immich](https://immich.app) timeline, without losing them.

## The problem

Screenshots pile up next to the family photos: tickets, chats, menus, boarding
passes. They fill the timeline and show up in "On this day" memories. Immich has no
screenshot filter, and moving them to the Locked Folder hides them everywhere,
albums and search included.

## What this does

1. Finds your screenshots by file name or folder: `Screenshot_...`,
   `Captura de pantalla ...`, `Bildschirmfoto ...`, `.../Screenshots/...`
   and a few other languages.
2. Puts them in an album, `Screenshots` by default, created if missing.
3. Archives them, so they leave the timeline and memories but stay in the album
   and in search.

It never deletes anything, and it only changes what is missing, so it is safe to run
every night. Videos are left alone (screen recordings are rarer and often wanted).

## Usage

Python 3.9+, standard library only. Runs anywhere that can reach Immich.

```sh
export IMMICH_URL=http://immich.local:2283
export IMMICH_API_KEY=...        # key of the photos' owner

# 1. See what would happen. Changes nothing.
./immich_screenshot_album.py plan

# 2. Do it
./immich_screenshot_album.py apply
```

The key needs `asset.read`, `asset.update`, `album.read`, `album.create` and
`albumAsset.create`. Each user runs it with their own key.

Options: `--album NAME`, `--pattern TEXT` (repeatable; replaces the default list),
`--no-archive` (only fill the album), `--key-file FILE`.

Every night, for example with cron:

```cron
40 3 * * * IMMICH_URL=http://immich.local:2283 /path/to/immich_screenshot_album.py apply --key-file /path/to/key
```

## What counts as a screenshot

A word from the list that starts the file name or follows `_`, `-`, `.` or a space,
or that names a folder in its path. `myscreenshot.jpg` is not one;
`IMG_0001.PNG` inside a `Screenshots` folder is.

To bring one back to the timeline, unarchive it and take it out of the album: the
next run would archive it again otherwise. Or run with `--no-archive`.

## Safety

- `plan` is the default and only reads.
- Screenshots are archived only after they are in the album, so none disappears.
- Only the key owner's photos are touched.

Tested with Immich v3.3.5: `plan` against a real library of about 129,000 assets (same
result as the script it comes from, which has run every night since October 2026), and
the whole cycle with `test_cycle.py`, which fakes the Immich API.

## License

MIT

Made by [Manel García Pérez](https://manel.latribu.casa) for his family's photo library.
