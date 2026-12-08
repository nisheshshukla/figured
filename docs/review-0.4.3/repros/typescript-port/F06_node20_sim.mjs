// Simulate a runtime without "JSON.parse source text access" (Node 20 / V8 11.3, Safari < 18.4, Firefox < 135):
// the reviver gets (key, value) only, no third `context` argument.
const orig = JSON.parse;
JSON.parse = function (text, reviver) {
  return typeof reviver === "function" ? orig.call(JSON, text, function (k, v) { return reviver.call(this, k, v); }) : orig.call(JSON, text);
};
