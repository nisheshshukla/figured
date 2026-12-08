#!/usr/bin/env node
/// <reference types="node" />
// figured-mcp -- <server command>: see ../mcp.ts.
import { main } from "../mcp.ts";

main().then(
  (code) => {
    // let what is still being written to the client finish, then exit with the server's code
    process.exitCode = code & 0xff;
    setTimeout(() => process.exit(code & 0xff), 2000).unref();
  },
  (err: unknown) => {
    process.stderr.write(`figured-mcp: ${err instanceof Error ? err.stack : String(err)}\n`);
    process.exit(1);
  },
);
