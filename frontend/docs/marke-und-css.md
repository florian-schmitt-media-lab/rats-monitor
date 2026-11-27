# Marke im CSS: Token-Schichten und Schrift

> Lesen vor Styling-Arbeit an dieser App. Die Markenwerte selbst (Farbpalette,
> Schrift) stehen als erste Token-Schicht `--marke-*` in `app/globals.css` und
> die Schrift in `app/layout.tsx`: dort nachlesen, nicht schätzen.

## Kein Tailwind

Das Design liegt als handgeschriebenes CSS in `app/globals.css`
(Next.js 16, App Router, TypeScript, pnpm).

## Zwei Token-Schichten

Eine helle, graue Arbeitsfläche, weiße Karten mit 15 px Rundung, eine dunkle
Akzentfarbe als Träger, Rot **ausschließlich** als Signal (ungelesen, „dein
Thema"). Die Tokens in `globals.css`
liegen in **zwei Schichten**: `--marke-*` sind die reinen Markenwerte, alles
andere (`--bg`, `--panel`, `--accent`, `--signal`, …) sind Rollen. Im übrigen
CSS kommen **nur die Rollen** vor — ein Rebrand tauscht die erste Schicht.
Die Schrift (Source Sans 3) wird über `next/font` selbst gehostet.

## In `font-variation-settings` steht NUR `opsz`, nie `wght`

Die Eigenschaft wird vererbt und schlägt `font-weight`: das `"wght" 400` am `body` (bis
2026-08-18) machte JEDES `font-weight` im Frontend wirkungslos — sichtbar
daran, dass das `<strong>` in den Kurzzusammenfassungen aussah wie normaler
Text. Das Gewicht setzt immer `font-weight`, und nur auf die
Schnitte 400/500/600/700/900 (keine Zwischenwerte wie 650); Hervorhebung im
Fließtext ist **700**. `lib/typografie-css.test.ts` hält beides fest.
