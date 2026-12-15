# My movie list

Add an IMDb ID on its own line in `data/<year>.txt`, where the year is
when you watched it. Create a new year file when needed. For example:

```text
tt2084970
```

Push to `main` and the GitHub Actions workflow looks up short entries without
an existing `img/<id>.jpg` using OMDb. It saves the poster and replaces the
line with CSV fields: IMDb ID, title, release year, and actors. Entries that
cannot be fetched remain unchanged and can be retried on a later push.
Existing enriched entries are left alone.

Set the repository Actions secret `api_key` to an [OMDb API key](https://www.omdbapi.com/apikey.aspx).
The workflow needs permission to write repository contents; branch protection
must permit its commits to `main`.

## Display

```sh
npm install
npm run dev
```

The React app reads the year files and posters at build time. Run `npm run build`
to produce the static site in `dist`. Import the repository into Vercel using
the Vite defaults (`npm run build`, output directory `dist`); deployments need
to rebuild after the enriched data and posters are pushed.
