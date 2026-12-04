# Double Exclam on Vercel

The chess trainer as a website: Play & Coach, My Games, Game Review, Analysis, My Openings, Report & Plan, Puzzles
(Rated, Rush, Chess.com games, My mistakes, Famous games), Drills and optional accounts. Stockfish does all the chess;
the trained model and the legacy pages are not part of this copy.

Visitors only ever get the page in `public/`. The Python in `api/` and `dx/` runs on Vercel's servers.

## Put it online

1. Make a new GitHub repository and push the contents of this folder to it (this folder is the repository root).
2. On vercel.com: **Add New → Project**, import that repository. Framework preset **Other**, no build command, no
   output directory. Press **Deploy**.
3. Recommended, for accounts and saved game reviews: in the project open **Storage → Create Database → Upstash
   (Redis)** and connect it to the project. Vercel adds `KV_REST_API_URL` and `KV_REST_API_TOKEN` by itself.
   Redeploy once (settings only reach a new deployment). To check, open `https://<your-site>/api/storage`: it should
   say `"check": "ok"`. Until then sign-in is switched off with a message saying so.
4. Open the site. Each visitor adds their own free Groq key in the page (console.groq.com/keys). It stays in their
   browser and is sent with their requests; the server never stores it.

From a terminal instead: `npx vercel` in this folder, then `npx vercel --prod`.

## Moving an account from your PC

Run on your PC:  python trainer/port_account.py <your account name>  (add  --reviews <chess.com name>  to copy your
reviewed games too). It asks for KV_REST_API_URL and KV_REST_API_TOKEN from the database's page in Vercel (Storage).
The same password works on the site afterwards.

## Good to know

- Stockfish (the official Linux build, about 80 MB) is downloaded from GitHub when a server starts, which adds a
  few seconds to the first request after a quiet spell. Set `STOCKFISH_URL` to use another build.
- A request may run for 60 seconds (`maxDuration` in vercel.json). Reviewing your games happens one or two games per
  request; the page sends the rest by itself.
- Optional environment variables: `REVIEW_NODES` (Stockfish effort per position in a review, default 300000; lower is
  faster), `SF_THREADS`, `SF_HASH`, `REVIEW_BUDGET` (seconds per review request, default 40).
- Puzzles come from the Lichess puzzle API and from chess.com games that Stockfish mines on the fly; a starter set
  ships in `dx/data/puzzles/`.

## Credits

Pieces: the cburnett set by Colin M.L. Burnett (GPLv2 or later). Engine: Stockfish (GPLv3), downloaded at run time.
Puzzles: Lichess puzzle database (CC0). Games: chess.com's public API.

This folder is generated: change the files in `trainer/` and run `python trainer/build.py --vercel` again.
