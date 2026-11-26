const assert = require("node:assert/strict");
const { test } = require("node:test");
const { spawn } = require("node:child_process");
const path = require("node:path");
const { ContractFactory, JsonRpcProvider, parseUnits } = require("ethers");
const compile = require("../build.cjs");

const u = n => parseUnits(n, 6);
const w = n => parseUnits(n, 18);
const wait = async promise => (await promise).wait();

test("two consecutive demo runs, roles, exact HF boundaries, repayment and withdrawals", async () => {
  const binary = process.env.ANVIL || path.join(__dirname,
    "../node_modules/@foundry-rs/anvil-win32-amd64/bin/anvil.exe");
  const processHandle = spawn(binary, ["--port", "18545", "--silent"], {windowsHide:true});
  const exited = new Promise((resolve, reject) => {
    processHandle.once("exit", resolve);
    processHandle.once("error", reject);
  });
  const endpoint = "http://127.0.0.1:18545";
  const rpc = new JsonRpcProvider(endpoint, 31337, {staticNetwork:true, cacheTimeout:-1});
  try {
    await Promise.race([exited.then(() => {throw Error("Anvil exited before tests");}), (async () => {
      for (let i=0; i<100; i++) {
        try { await rpc.send("eth_chainId", []); return; } catch {}
        await new Promise(resolve => setTimeout(resolve,50));
      }
      throw Error("Anvil unavailable.");
    })()]);
    const [admin, borrower, liquidator] = await Promise.all([0,1,2].map(i=>rpc.getSigner(i)));
    const owner = await borrower.getAddress();
    const keeper = await liquidator.getAddress();
    const mock = compile("test/MockToken.sol").MockToken;
    const demo = compile("src/DemoLending.sol").DemoLending;
    async function deploy(definition, ...args) {
      const contract = await new ContractFactory(definition.abi, definition.evm.bytecode.object, admin).deploy(...args);
      return contract.waitForDeployment();
    }
    const weth = await deploy(mock,18);
    const usdc = await deploy(mock,6);
    const pool = await deploy(demo,weth.target,usdc.target,await admin.getAddress(),u("3000"));
    const user = pool.connect(borrower);
    const bot = pool.connect(liquidator);
    const balance = async (collateral,debt) => assert.deepEqual([...(await pool.positions(owner))],[collateral,debt]);
    const price = n => wait(pool.setPrice(u(n)));
    const quote = async () => [...(await pool.liquidationQuote(owner))];
    await wait(weth.mint(owner,w("0.014375")));
    await wait(usdc.mint(pool.target,u("20")));
    await wait(usdc.mint(keeper,u("30")));
    await assert.rejects(user.deposit.staticCall(w("0.01")));
    await wait(weth.connect(borrower).approve(pool.target,w("0.02")));
    await wait(usdc.connect(borrower).approve(pool.target,u("10")));
    await wait(usdc.connect(liquidator).approve(pool.target,u("30")));
    await wait(user.deposit(w("0.01")));
    await assert.rejects(user.borrow.staticCall(u("21.000001")));
    await assert.rejects(user.borrow.staticCall(u("21")));
    await assert.rejects(user.setPrice.staticCall(u("2400")));
    await assert.rejects(bot.withdraw.staticCall(1n));
    await wait(user.borrow(u("20")));
    for (const [p, expected] of [["2500","0"],["2499.999999","10"],
      ["2375.000001","10"],["2375","20"]]) {
      await price(p);
      assert.equal((await quote())[0],u(expected));
    }
    await price("2400");
    const half = await quote();
    assert.deepEqual(half,[u("10"),w("0.004375")]);
    await assert.rejects(bot.liquidate.staticCall(owner,half[0],half[1]+1n));
    const receipt = await wait(bot.liquidate(owner,...half));
    const event = receipt.logs.find(log=>log.fragment?.name==="Liquidated");
    assert.deepEqual([...event.args],[owner,keeper,...half]);
    await balance(w("0.005625"),u("10"));
    assert.deepEqual(await quote(),[0n,0n]);
    const available = await pool.maxWithdraw(owner);
    assert.equal(available,416666666666666n);
    await assert.rejects(user.withdraw.staticCall(available+1n));
    await wait(user.repay(u("5")));
    assert.ok(await pool.maxWithdraw(owner)>available);
    await wait(user.repay(u("5")));
    await wait(user.withdraw(await pool.maxWithdraw(owner)));
    await balance(0n,0n);
    await price("3000");
    await wait(user.deposit(w("0.01")));
    await wait(user.borrow(u("20")));
    await price("1500");
    assert.equal((await quote())[0],u("14.285714"));
    await price("2250");
    const full = await quote();
    assert.deepEqual(full,[u("20"),9333333333333333n]);
    await wait(bot.liquidate(owner,...full));
    await balance(666666666666667n,0n);
    await wait(user.withdraw(await pool.maxWithdraw(owner)));
    assert.equal(await usdc.balanceOf(pool.target),u("20"));
    assert.equal(await weth.balanceOf(keeper),half[1]+full[1]);
    await balance(0n,0n);
  } finally {
    rpc.destroy();
    processHandle.kill();
    await exited;
  }
});
