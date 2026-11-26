const fs = require("node:fs");
const path = require("node:path");
const solc = require("solc");
const here = __dirname;

function compile(file) {
  const source = fs.readFileSync(path.join(here, file), "utf8").replace(/^\uFEFF/, "");
  const output = JSON.parse(solc.compile(JSON.stringify({
    language: "Solidity",
    sources: { [file]: { content: source } },
    settings: { evmVersion: "shanghai", outputSelection: { "*": { "*": ["abi", "evm.bytecode.object"] } } }
  })));
  const errors = (output.errors || []).filter(error => error.severity === "error");
  if (errors.length) throw new Error(errors.map(error => error.formattedMessage).join("\n"));
  return output.contracts[file];
}

if (require.main === module) {
  const { abi, evm } = compile("src/DemoLending.sol").DemoLending;
  fs.writeFileSync(path.join(here, "artifact.json"), JSON.stringify({ abi, bytecode: "0x" + evm.bytecode.object }));
  console.log("Compiled DemoLending with", solc.version());
}
module.exports = compile;

