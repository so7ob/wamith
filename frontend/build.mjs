import { build } from 'esbuild'
import { readFileSync, writeFileSync, mkdirSync, rmSync } from 'node:fs'
import { join } from 'node:path'
const connected = process.argv[2] === 'connected'
const review = process.argv[2] === 'review'
const dir = 'dist/' + (connected ? 'connected' : review ? 'review' : 'standard')
const assets = process.env.WAMITH_ASSETS
const asset = (name) =>
  'data:' +
  (name.endsWith('.svg') ? 'image/svg+xml' : 'font/ttf') +
  ';base64,' +
  readFileSync(join(assets, name)).toString('base64')
rmSync(dir, { recursive: true, force: true })
mkdirSync(dir, { recursive: true })
const result = await build({
  entryPoints: [connected ? 'src/connected.tsx' : 'src/main.tsx'],
  outfile: dir + '/app.js',
  bundle: true,
  write: false,
  metafile: true,
  legalComments: 'inline',
  target: 'es2022',
  minify: true,
  define: { REVIEW: String(review), 'process.env.NODE_ENV': '"production"' },
})
const inputs = Object.keys(result.metafile.inputs)
if (
  connected &&
  inputs.some((x) =>
    /^src\/(data|scenarios|samples|main|editor|review|notes)\./.test(x),
  )
)
  throw Error('Sample code in connected application')
if (!review && inputs.some((x) => /review|notes/i.test(x)))
  throw Error('Unexpected review dependency')
let html =
  '<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,interactive-widget=resizes-content"><title>وميض · Wamith</title>'
let css = ''
if (assets) {
  for (const [name, family, weight] of [
    ['regular', 'Wamith', 400],
    ['bold', 'Wamith', 700],
    ['kufi', 'Kufi', 700],
    ['naskh', 'Naskh', 400],
    ['naskh-bold', 'Naskh', 700],
  ])
    css +=
      '@font-face{font-family:' +
      family +
      ';font-weight:' +
      weight +
      ';src:url(' +
      asset(name + '.ttf') +
      ')}'
  for (const name of ['brand', 'symbol'])
    css +=
      '.' +
      name +
      '{background-image:url(' +
      asset(name + '.svg') +
      ');color:transparent!important}'
  html += '<link rel="icon" href="' + asset('symbol.svg') + '">'
}
for (const file of result.outputFiles) {
  if (file.path.endsWith('.css')) css += file.text
  else if (file.path.endsWith('.js'))
    html +=
      '<body><div id="root"></div><script>' +
      file.text.replace(/<\/script/gi, '<\\/script') +
      '</script>'
}
writeFileSync(
  dir + '/index.html',
  html.replace('<body>', () => '<style>' + css + '</style><body>') +
    '</body></html>',
)
console.log(
  dir,
  assets ? 'local assets' : 'text fallback',
  inputs.filter((x) => x.startsWith('src/')),
)
