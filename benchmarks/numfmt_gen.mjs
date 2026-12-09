// Renders numbers the way CLDR writes them, with Node's ICU (Intl.NumberFormat), for benchmarks/numfmt_suite.py.
// The renderings are the outside source: neither the strings nor the rounding come from figured.
//
//   node benchmarks/numfmt_gen.mjs requests.json renderings.json
//
// requests.json: [{"locale": "en-IN", "options": {...Intl.NumberFormat options}, "values": [1234567, ...]}, ...]
// renderings.json: {"node", "icu", "cldr", "renderings": [["12,34,567", ...], ...]}, one list per request.
import { readFileSync, writeFileSync } from "node:fs";

const [input, output] = process.argv.slice(2);
const requests = JSON.parse(readFileSync(input, "utf8"));
const renderings = requests.map(({ locale, options, values }) => {
  const f = new Intl.NumberFormat(locale, options);
  return values.map((v) => f.format(v));
});
const { node, icu, cldr } = process.versions;
writeFileSync(output, JSON.stringify({ node, icu, cldr, renderings }));
