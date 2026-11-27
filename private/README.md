# private/

Everything in this folder except this file is gitignored.

`private.json` holds booking numbers, PINs, PNRs and names. `just build-private`
merges it into a full copy of the app at `dist/private/`. That copy is never
published. `just check-public` fails if any value from `private.json` shows up
in the sanitised build.
