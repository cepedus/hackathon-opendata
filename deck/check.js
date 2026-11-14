import assert from "node:assert/strict"
import { evaluate } from "@mdx-js/mdx"
import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import * as runtime from "react/jsx-runtime"
import remarkGfm from "remark-gfm"

process.chdir(import.meta.dir)
const source = await Bun.file("deck.mdx").text()
const html = await Bun.file("dist/index.html").text()
const config = Bun.TOML.parse(await Bun.file("deckx.toml").text())
assert.equal((source.match(/<Slide\b/g) ?? []).length, 12)
assert.equal(config.theme, "dark")
assert(!/<Slide\b[^>]*\btheme=/.test(source), "Keep one palette across the deck")
assert(!source.includes("—"))
assert(!/<script\b[^>]*\bsrc=|<link\b[^>]*\brel=["']stylesheet/i.test(html))

const { default: Content } = await evaluate(
  source.replace('from "deckx"', 'from "@samuelcolvin/deckx"'),
  { ...runtime, baseUrl: import.meta.url, remarkPlugins: [remarkGfm] },
)
const rendered = renderToStaticMarkup(createElement(Content))
assert.equal((rendered.match(/<section\b[^>]*class="slide(?:[ "])/g) ?? []).length, 12)
const ids = [...source.matchAll(/<Slide\b[^>]*\bid="([^"]+)"/g)].map(match => match[1])
assert.equal(new Set(ids).size, 12)
assert.deepEqual(ids.slice(0, 4), ["cover", "target", "problem", "solution"])
assert(ids.indexOf("pilot") < ids.indexOf("roadmap"))
const tabs = new Set(config.tabs.map(tab => tab.id))
for (const match of source.matchAll(/<Slide\b[^>]*\btab="([^"]+)"/g)) assert(tabs.has(match[1]))
for (const phrase of ["Save a watch. Review what changes.", "Every indicator needs an explanation.",
  "The first run saves a baseline.", "local RSS feed", "These features are not implemented.",
  "NGOs", "Anti-corruption agencies", "The dashboard is proposed.",
  "reviewed evidence", "Indicators, not accusations."]) {
  assert(rendered.includes(phrase))
  assert(html.includes(phrase), "Rebuild the HTML after source changes")
}
const roadmap = source.match(/<Slide\b[^>]*\bid="roadmap"[^>]*>([\s\S]*?)<\/Slide>/)?.[1]
assert(roadmap)
for (const phrase of ["After the first working release", "External alerts.",
  "Investigation plans and scopes.", "Generate drafts automatically.", "Let reviewers edit",
  "Investigation tracking.", "Feedback loop, later.", "Drafts need reviewer approval.",
  "Validate findings through human review"]) {
  assert(roadmap.includes(phrase), `Roadmap condition absent: ${phrase}`)
  assert(rendered.includes(phrase))
  assert(html.includes(phrase), "Rebuild the HTML after roadmap changes")
}
assert.equal((rendered.match(/<table\b/g) ?? []).length, 2)
const readme = await Bun.file("../README.md").text()
for (const selector of ["buyer:SIRET", "siren:SIREN", "department:code", "cpv:code"]) {
  assert(rendered.includes(selector))
  assert(readme.includes(selector))
}
for (let id = 1; id <= 9; id++) {
  assert(rendered.includes(`P${id}:`))
  assert(readme.includes(`P${id}`))
}
for (const obsolete of ["20009461300011", "extended-run.json", "3,999", "5.07M", "Hello, world"]) {
  assert(!rendered.includes(obsolete), "Keep run-specific results out of the platform deck")
  assert(!html.includes(obsolete), "Rebuild the HTML after source changes")
}
console.log("PASS: 12 slides, target/problem/solution order, future feature limits, README selectors, one palette, and offline assets")
