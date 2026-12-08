import { trace } from "../../../../js/src/index.ts";
import { dumps } from "../../../../js/src/py.ts";
for (const [text, rows] of [["The four came to 5,819.95.", [[1017.65, 1484.64, 1486.97, 1830.69]]]] as const) {
  const m = trace(text, rows, { ignoreBelow: 0 }).toDict().figures[0]!.match;
  console.log("TS", JSON.stringify(m));
}
