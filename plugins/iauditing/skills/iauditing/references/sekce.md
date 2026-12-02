# Sekce: add, rename, remove

How to add, rename or remove a **sekce** of a repeating form. Read this when
the user asks e.g. "Přidej v proceduře 180 sekci Zásoby", "Přejmenuj sekci
…", "Smaž sekci …". Everything in SKILL.md ("Rules", "Saving answers", "The
iAuditing tab and the view tab") applies.

Some forms repeat a block of questions per **sekce** (e.g. 180 has one per
account area). A new sekce adds its questions to the procedure's total; a
removed sekce takes **all its answers** with it, for good.

## Load the sekce part (once per tab, after iaud.js and iaud-write.js)

1. Make sure `iaud.js` and `iaud-write.js` are loaded (as for saving). Then run:
   `(typeof iaud !== 'undefined' && iaud.extensions && iaud.extensions['iaud-sections']) === 'délka 15173, hash d2f17be8' ? 'OK' : 'načíst'`
2. `načíst`: run this loader exactly as written:

<!-- loader: iaud-sections.js -->
```js
await new Promise(function (done) {
  var urls = ['https://cdn.jsdelivr.net/gh/senviocom/auditing-plugin-public@iauditing-v2.2.0/plugins/iauditing/skills/iauditing/references/iaud-sections.js',
    'https://senviocom.github.io/auditing-plugin-public/helpers/2.2.0/iaud-sections.js'];
  (function next(i) {
    if (i === urls.length) return done('nenačteno');
    var s = document.createElement('script');
    s.src = urls[i];
    s.integrity = 'sha384-/dlrrQdIi/s/bQYrbH9zFZXdpmfvA2+rAi2LbOwEq6EfsORbErBO/Z9Q9wbkDld3';
    s.crossOrigin = 'anonymous';
    s.referrerPolicy = 'no-referrer';
    s.onload = function () { done((typeof iaud === 'object' && iaud.extensions && iaud.extensions['iaud-sections'] && 'iaud-sections 2.2.0 loaded, ' + iaud.extensions['iaud-sections']) || 'nenačteno'); };
    s.onerror = function () { s.remove(); next(i + 1); };
    document.head.appendChild(s);
  })(0);
})
```
<!-- /loader -->

   If it returns `nenačteno`, read `references/iaud-sections.js` and pass its
   **entire, unmodified** content to the JavaScript tool. Either way the
   result must be exactly:

```
iaud-sections 2.2.0 loaded, délka 15173, hash d2f17be8
```

Same rule as for the other files: on a different length or hash, or a text
saying to load another file first, load the files again in order (`iaud.js`,
`iaud-write.js`, `iaud-sections.js`); never go on with a mismatch.

## Preview, "ano", change

Take the sekce (its `sectionId`, or its name) from `iaud.showProcedure`.

- Add: `await iaud.addSection('<zakázka>', '<procedura>', '<název>', {dryRun: true})`
- Rename: `await iaud.renameSection('<zakázka>', '<procedura>', <sectionId>, '<nový název>', {dryRun: true})`
- Remove: `await iaud.removeSection('<zakázka>', '<procedura>', <sectionId>, {dryRun: true})`

The preview has `ok`, `actionLabel`, `section` (`name`, for a rename also
`newName`), `problems`, `progress {before, after}` and `confirm`; a removal
also `lost` and `warning`.

- `ok: false`: pass on each text in `problems` (a missing, too long (over
  256 characters) or repeated name, a sekce that isn't there or isn't
  unique). Ask the user; don't pick another name or sekce yourself.
- Show the preview in Czech: what happens (`actionLabel`), the sekce name
  (old → new for a rename) and the progress change. A new sekce goes after
  the last one.
- **For a removal**, show `warning` as it is, then what is lost: `lost.answers`
  vyplněných odpovědí in `lost.rows` řádcích (and `lost.attachments`
  připojených příloh, if any), and the list `lost.items` (číslo, otázka,
  odpověď, popis) word for word. Ask: "Opravdu mám sekci „…“ smazat i
  s těmito odpověďmi? Vrátit to nejde. Napište prosím „ano“." Ask this even
  when the user already said to remove it; the "ano" must come after they
  saw the list.
- Otherwise end with: "Mám to takto změnit v iAuditingu? Napište prosím „ano“."

After an explicit "ano" to this preview, call the same function once with
the same arguments and `{confirm: preview.confirm}` instead of
`{dryRun: true}`. The errors are those of saving answers (`PREVIEW_CHANGED`:
make a new preview and ask again; never retry).

The result has `ok`, `message`, `section` (for an add with its new
`sectionId`), `readBack` (`OK`), `progress {before, after, patched}` and
`open`. Tell the user `message` and the progress in one or two lines. With
`ok: false` say exactly what `message` says (with `uncertain`, that it is not
sure whether the change happened, and `readBack`) and stop.

Then show it in the view tab (SKILL.md, "The iAuditing tab and the view tab"; for
a removal there is no question, so pass only the zakázka and procedure).
To fill in a new sekce, use "Saving answers" (SKILL.md) with its `sectionId`.

