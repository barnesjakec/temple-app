# Temple app

Data and assets for an iPhone app about Latter-day Saint temples (Expo / React Native, built in the cloud).
Not affiliated with or endorsed by The Church of Jesus Christ of Latter-day Saints.

## What's here

- `data/temples.json`: every temple from Wikipedia with status, coordinates, dates, floor and site area,
  height where listed, a free-licensed Commons photo with author and license, and game difficulty hints.
- `silhouettes/`: Guess the Temple silhouettes, `credits.json` (photographer and license per silhouette)
  and `review-sheet.png` (photo beside silhouette, for checking by eye).
- `scripts/`: the builders. `.github/workflows/build-data.yml` runs them on GitHub weekly and on demand.

## Sources and licenses

- Facts: Wikipedia (CC BY-SA 4.0). Photos: Wikimedia Commons, each with its own license; non-free files are skipped.
- Silhouettes are adaptations of their source photos and carry that photo's license (share-alike where the photo is).
- Nothing is collected from Church websites.
