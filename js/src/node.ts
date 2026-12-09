/// <reference types="node" />
/**
 * Node-only helpers, kept out of the core entries so "@nisheshshukla/figured" and "@nisheshshukla/figured/agents" import nothing from
 * Node and run in browsers and edge runtimes.
 *
 *     import { openAuditLog } from "@nisheshshukla/figured/node";
 *     const log = openAuditLog("figured-audit.jsonl", { redact: true });   // as Python's AuditLog(path)
 *     const guard = new Guard({ audit: log });
 *     ...
 *     log.close();
 */

import * as fs from "node:fs";
import { AuditLog, type AuditLogOptions, type AuditWriter } from "./agents/audit.ts";

/**
 * A file opened for appending, created with mode 0600 (owner only), as an AuditLog writer: each entry
 * is one synchronous write on an O_APPEND descriptor, so lines from several processes do not mix.
 */
export function fileSink(path: string): AuditWriter & { readonly path: string; close(): void } {
  const { O_CREAT, O_APPEND, O_WRONLY } = fs.constants;
  let fd: number | null = fs.openSync(path, O_CREAT | O_APPEND | O_WRONLY, 0o600);
  return {
    path,
    write(text: string): void {
      if (fd === null) throw new Error(`${path} is closed`);
      fs.writeSync(fd, Buffer.from(text, "utf8"));
    },
    close(): void {
      if (fd !== null) fs.closeSync(fd);
      fd = null;
    },
  };
}

/** An AuditLog that appends to `path` (created 0600); `close()` closes the file. */
export function openAuditLog(path: string, options: Omit<AuditLogOptions, "ownsSink"> = {}): AuditLog {
  return new AuditLog(fileSink(path), { ...options, ownsSink: true });
}

export { AuditLog, type AuditEntry, type AuditLogOptions, type AuditSink, type AuditWriter, type RecordOptions } from "./agents/audit.ts";
