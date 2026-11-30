# Draft translations

Planned, not built.

A first-pass translation of each graphic novel, close enough for a human translator to finish.
The English is never changed; each language is a separate layer of text over the same art.

## Languages

| Code  | Language            | Notes                                              |
|-------|---------------------|----------------------------------------------------|
| es-CO | Colombian Spanish   | glossary sets usted / tú / vos per relationship    |
| es-419| Latin American Spanish | neutral: ustedes for plural "you", no regional slang |
| es-ES | Spain Spanish       | vosotros, Spain vocabulary (ordenador, móvil)      |
| pt-BR | Brazilian Portuguese|                                                    |
| fr    | French              | needs the œ / Œ glyph (see Font)                   |

The three Spanish editions are there to show that one book can have regional versions of the
same language. Each one is translated from the English with its own glossary; none is adapted
from another, so a mistake in one does not spread. The language code is just a folder name and a
glossary, so adding another region (es-MX, pt-PT) needs no code.

**Spanish comparison**: the spreadsheet export for any Spanish edition gets an extra
`es-compare` tab with English, es-CO, es-419 and es-ES side by side, showing only the lines where
they differ. The preview's language picker can show any two of them next to each other.

## Why it is cheap

Lettering is already a separate layer (`app/lettering.py`): every balloon, caption, screen and
sign is text in the layout items, drawn over art that has no words. A translated page is the
same art with different item text. No image model runs, and re-lettering costs nothing.

## Pieces

1. **Glossary**: `worlds/{world}/bible/glossary.<lang>.md`. Lists names that stay in English,
   terms with a fixed translation, and how characters address each other (formal or informal).
   The translator fills it in once and every chapter follows it.

2. **Draft**: `app/translate.py`. One chapter per call to Claude Opus 5.5. Each call gets the
   items (text, type, speaker, page, index), the panel descriptions, the character voice notes
   and the glossary. It returns JSON `[{page, i, text}]`. Doing a whole chapter at once keeps
   voice and jokes consistent.

3. **Storage**: `translations/<lang>/items.json`, kept in the object store like all other work.
   Each entry is `{page, i, en, draft, final, status}`. `en` is a copy of the English the line
   was translated from. When the English changes, the line is marked `stale`.

4. **Fit check**: letter each page in the language and compare each balloon's size with the
   English one. Balloons more than ~20% bigger are re-asked once for a shorter line. Any still
   too big are flagged `long` for the translator.

5. **Spreadsheet**: export and import `.xlsx` (openpyxl, a new dependency), one tab per chapter.
   - Columns: page, item, type, speaker, English, draft, final, status, notes.
   - Only `final` and `notes` are edited. Import reads them back; a blank `final` means "use
     the draft".
   - Rows whose English no longer matches on import are rejected and listed, not applied.
   - A `flags` tab lists sound effects and words painted into the art (these are not translated,
     see Limits), stale lines and long lines.

6. **Side-by-side preview**: read-only page in the app, reusing the proof page. English lettered
   page on the left, the language on the right, from the current draft/final text. A language
   picker, page arrows, long or stale balloons outlined. After a spreadsheet import, the
   preview updates without redrawing anything.

7. **Export**: lettered PNGs and a PDF per language in `deliverables/<book>/<lang>/`, the same
   way the English is exported.

## Font

Comic Neue Bold has every accented letter these languages need except œ and Œ (French: cœur,
sœur). Add them with `scripts/font_outlines.py`. Until then, fall back to "oe" through
`FALLBACK` in `lettering.py`.

## Limits

- Sound effects are drawn into the art by default (`sfx_in_art`). They stay in English and are
  flagged. Prosperity has 8. A book set to `"sfx": "layer"` gets them translated like
  everything else.
- Words the image model painted into the art (signs, screens that are not layer items) stay in
  English and are flagged.
- This is a draft for a translator, not a finished translation.

## Size and cost

- Prosperity: about 507 items, roughly 5–8k words.
- Model cost: under $5 per language for the draft, about the same for the shortening pass.
  Five languages: under $50 for the whole book.
- Build:

  | Work                                  | Days |
  |---------------------------------------|------|
  | Translate step, storage, stale marks  | 1    |
  | Fit check and shortening              | ½    |
  | Spreadsheet export and import         | ½    |
| Spanish comparison tab                | ¼    |
  | Side-by-side preview                  | ½–1  |
  | Export, font fix                      | ½    |
  | **Total**                             | ~3   |

## Order

Glossary, then translate, then the spreadsheet round trip, then fit check, then preview, then
export. Try es-CO, es-419 and es-ES on one chapter first: the comparison tab shows whether the
regions really come out different. Have a translator check them before running every language
on the whole book.
