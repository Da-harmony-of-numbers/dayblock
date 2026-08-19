#!/usr/bin/env node

"use strict";

const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const ARCHIVES = {
  arm64: "DayBlock-macOS-arm64.zip",
  x64: "DayBlock-macOS-x64.zip",
};

function fail(message) {
  process.stderr.write(`dayblock-macos: ${message}\n`);
  process.exitCode = 1;
}

function usage() {
  process.stdout.write(
    [
      "DayBlock for macOS",
      "",
      "Usage:",
      "  dayblock-macos install [directory]",
      "  dayblock-macos open [directory]",
      "  dayblock-macos path [directory]",
      "",
      "The default installation directory is ~/Applications.",
      "",
    ].join("\n"),
  );
}

if (process.platform !== "darwin") {
  fail("this package can only install DayBlock on macOS");
} else if (!ARCHIVES[process.arch]) {
  fail(`unsupported Mac architecture: ${process.arch}`);
} else {
  const command = process.argv[2] || "help";
  const targetDirectory = path.resolve(process.argv[3] || path.join(os.homedir(), "Applications"));
  const appPath = path.join(targetDirectory, "DayBlock.app");
  const archivePath = path.join(__dirname, "..", "dist", ARCHIVES[process.arch]);

  if (command === "install") {
    if (!fs.existsSync(archivePath)) {
      fail(`packaged app archive is missing: ${archivePath}`);
    } else {
      fs.mkdirSync(targetDirectory, { recursive: true });
      fs.rmSync(appPath, { recursive: true, force: true });
      execFileSync("/usr/bin/ditto", ["-x", "-k", archivePath, targetDirectory], { stdio: "inherit" });
      execFileSync("/usr/bin/xattr", ["-cr", appPath], { stdio: "inherit" });
      process.stdout.write(`Installed DayBlock at ${appPath}\n`);
    }
  } else if (command === "open") {
    if (!fs.existsSync(appPath)) {
      fail(`DayBlock is not installed at ${appPath}; run "dayblock-macos install" first`);
    } else {
      execFileSync("/usr/bin/open", [appPath], { stdio: "inherit" });
    }
  } else if (command === "path") {
    process.stdout.write(`${appPath}\n`);
  } else if (command === "help" || command === "--help" || command === "-h") {
    usage();
  } else {
    fail(`unknown command: ${command}`);
    usage();
  }
}
