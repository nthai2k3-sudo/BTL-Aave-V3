(() => {
  "use strict";
  const el = id => document.getElementById("demo-" + id);
  const buttons = [...document.querySelectorAll("[data-demo-action]")];
  const chain = "0xaa36a7";
  const rpc = "https://ethereum-sepolia-rpc.publicnode.com";
  const explorer = "https://sepolia.etherscan.io/";
  const usdc = "0x1c7D4B196Cb0C7B01d743Fbc6116a902379C7238";
  const initialPrice = 3000_000000n;
  const wethUnit = 10n ** 18n;
  const tokenAbi = [
    "function decimals() view returns (uint8)",
    "function balanceOf(address) view returns (uint256)",
    "function allowance(address,address) view returns (uint256)",
    "function approve(address,uint256) returns (bool)",
    "function transfer(address,uint256) returns (bool)"
  ];
  const roles = {
    deposit: "borrower", borrow: "borrower", setPrice: "admin", liquidate: "liquidator",
    repay: "borrower", withdraw: "borrower", approveWeth: "borrower",
    approveRepay: "borrower", approveLiquidate: "liquidator", fund: "admin"
  };
  const names = {borrower:"Người vay", admin:"Quản trị oracle", liquidator:"Liquidator"};
  const labels = Object.fromEntries(buttons.map(b => [b.dataset.demoAction, b.textContent]));
  labels.deploy = "Triển khai hợp đồng";
  const keys = ["weth", "borrower", "admin", "liquidator", "contract"];
  let config = JSON.parse(localStorage.getItem("sepolia-config") || "{}");
  let account, network, artifact, readProvider, snapshot, history = [], active = false;
  let busy = false, revision = 0, walletRevision = 0, target = 96n, selectedStage = "";

  function status(message) { el("status").textContent = message; }
  const format = (value, decimals = 6) => ethers.formatUnits(value, decimals);
  const amount = (id, decimals = 6) => {
    const value = ethers.parseUnits(el(id).value.trim().replace(",", "."), decimals);
    if (value <= 0n) throw Error("Nhập số lớn hơn 0.");
    return value;
  };
  const token = (address, runner = readProvider) => new ethers.Contract(address, tokenAbi, runner);
  const lending = (runner = readProvider) => new ethers.Contract(config.contract, artifact.abi, runner);
  const storageKey = () => "sepolia-history:" + chain + ":" + config.contract + ":" + config.borrower;
  const profile = () => Object.keys(names).find(role => config[role] === account);
  const errorText = error => error.code === 4001 || error.code === "ACTION_REJECTED"
    ? "Yêu cầu ký đã bị hủy." : error.shortMessage || error.message || String(error);

  function saveHistory() {
    localStorage.setItem(storageKey(), JSON.stringify(history));
  }

  const successful = tx => tx.state === "Thành công";
  const setupActions = new Set(["deploy", "fund", "approveWeth", "approveRepay", "approveLiquidate"]);

  function demoRuns(records) {
    const runs = [];
    let current;
    for (const tx of records) {
      if (tx.action === "deposit" && successful(tx) && tx.opensRun !== false) {
        current = {number: runs.length + 1, opened: tx, entries: []};
        runs.push(current);
      }
      if (current && !setupActions.has(tx.action) && !tx.setupPrice) current.entries.push(tx);
    }
    return runs;
  }

  function transactionList(records) {
    return records.slice().reverse().map(tx => {
      const li = document.createElement("li");
      const a = document.createElement("a");
      a.href = explorer + "tx/" + tx.hash;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = "Sepolia Etherscan";
      li.append(labels[tx.action] + " · " + tx.signer + " · " + tx.state +
        (tx.detail ? " · " + tx.detail : "") + " · ", a);
      return li;
    });
  }

  function describeRun(run) {
    const events = run.entries.filter(successful);
    const liquidations = events.filter(tx => tx.action === "liquidate");
    const withdrawals = events.filter(tx => tx.action === "withdraw");
    const withdrawn = withdrawals.reduce((sum, tx) => sum + BigInt(tx.withdrawn || 0), 0n);
    const scenario = [...new Set(liquidations.map(tx => tx.scenario
      ? "Giới hạn " + tx.scenario + "% nợ"
      : tx.repaid ? "Đã thanh lý " + format(BigInt(tx.repaid)) + " USDC" : "Đã thanh lý"))].join(" / ");
    const opened = run.opened.confirmedAt;
    return [
      "Dây " + run.number,
      opened ? new Date(opened).toLocaleString("vi-VN", {timeZone:"Asia/Ho_Chi_Minh"}) + " giờ VN" : "Chưa có thời điểm xác nhận",
      scenario || "Chưa thanh lý",
      withdrawals.some(tx => tx.withdrawn == null) ? "Chưa tải đủ số liệu rút" : "Đã rút " + format(withdrawn, 18) + " WETH"
    ].join(" · ");
  }

  function renderHistory() {
    const runs = demoRuns(history);
    const current = runs.at(-1);
    const awaiting = history.filter(tx => tx.state === "Đang chờ xác nhận");
    const entries = [...new Set([...(current?.entries || []), ...awaiting])];
    el("transactions").replaceChildren(...transactionList(entries));
    el("transactions-empty").hidden = !!entries.length;
    el("log-title").textContent = current ? "Giao dịch dây " + current.number : "Giao dịch dây hiện tại";
    if (el("history").hidden) return;
    const sections = runs.slice(0, -1).reverse().map(run => {
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = describeRun(run);
      const list = document.createElement("ol");
      list.append(...transactionList(run.entries));
      details.append(summary, list);
      return details;
    });
    const recorded = new Set(runs.flatMap(run => run.entries));
    const setup = history.filter(tx => !recorded.has(tx));
    if (setup.length) {
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "Thiết lập và giao dịch ngoài dây";
      const list = document.createElement("ol");
      list.append(...transactionList(setup));
      details.append(summary,list);
      sections.push(details);
    }
    el("history-list").replaceChildren(...sections);
    el("history-empty").hidden = !!sections.length;
  }

  function fillReceiptData(tx, receipt) {
    if (receipt.status !== 1) return;
    for (const log of receipt.logs) {
      if (log.address.toLowerCase() !== config.contract.toLowerCase()) continue;
      const event = lending().interface.parseLog(log);
      if (event?.name === "Liquidated" && tx.action === "liquidate") {
        tx.repaid = event.args.repaid.toString();
        tx.detail = format(event.args.repaid) + " USDC đã trả · " +
          format(event.args.seized, 18) + " WETH đã chuyển · thưởng 5%";
      } else if (event?.name === "Withdrawn" && tx.action === "withdraw") {
        tx.withdrawn = event.args.amount.toString();
        tx.detail = format(event.args.amount, 18) + " WETH đã rút";
      }
    }
  }

  async function loadHistoryDetails() {
    const scope = storageKey();
    const runs = demoRuns(history).slice(0, -1);
    const started = new Set(runs.map(run => run.opened));
    const missing = runs.flatMap(run => run.entries).filter(tx => successful(tx) &&
      ((started.has(tx) && !tx.confirmedAt) || (tx.action === "withdraw" && tx.withdrawn == null) ||
       (tx.action === "liquidate" && (tx.repaid == null || tx.scenario == null))));
    await Promise.allSettled(missing.map(async tx => {
      const receipt = await readProvider.getTransactionReceipt(tx.hash);
      if (!receipt || storageKey() !== scope || !history.includes(tx)) return;
      fillReceiptData(tx, receipt);
      if (tx.action === "liquidate" && tx.scenario == null && tx.repaid != null) {
        const c = lending();
        const at = {blockTag: receipt.blockNumber - 1};
        const [[collateral, debt], price, [quoted]] = await Promise.all([
          c.positions(config.borrower, at), c.price(at), c.liquidationQuote(config.borrower, at)
        ]);
        if (debt && quoted === BigInt(tx.repaid)) {
          tx.scenario = collateral * price * 8000n > debt * wethUnit * 9500n ? 50 : 100;
        }
      }
      if (started.has(tx)) {
        const block = await readProvider.getBlock(receipt.blockNumber);
        if (block) tx.confirmedAt = new Date(block.timestamp * 1000).toISOString();
      }
    }));
    if (storageKey() === scope) { saveHistory(); renderHistory(); }
  }

  function health(c, d, p) {
    if (!d) return "Đã hết nợ";
    const scaled = (c * p * 8n * 10000n) / (10n * d * wethUnit);
    return format(scaled, 4);
  }

  function nextStep(s) {
    if (!s.debt) {
      if (selectedStage === "settlement" && s.collateral) return ["5/5 · Rút WETH còn lại", "withdraw"];
      if (s.price !== initialPrice && !s.collateral) return ["Chuẩn bị lượt mới · Đặt lại giá", "setPrice"];
      return s.collateral ? ["2/4 · Vay USDC", "borrow"] : ["1/4 · Nạp WETH", "deposit"];
    }
    const adjusted = s.collateral * s.price * 8n;
    const owed = s.debt * wethUnit * 10n;
    if (selectedStage === "settlement") return ["5/5 · Xử lý vị thế còn lại", "repay"];
    if (adjusted < owed) return ["4/4 · Thanh lý", "liquidate"];
    return ["3/4 · Hạ giá oracle", "setPrice"];
  }

  function borrowLimit(s) {
    const capacity = s.collateral * s.price * 7n / (10n * wethUnit);
    return capacity > s.debt ? capacity - s.debt : 0n;
  }

  function borrowProblem(s, requested) {
    if (requested > borrowLimit(s)) return "Số tiền vay vượt giới hạn theo thế chấp.";
    if (requested > s.funds) return "Hợp đồng chỉ có " + format(s.funds) +
      " USDC khả dụng. Đổi sang ví quản trị và nạp thêm Circle USDC trên Sepolia.";
    return "";
  }

  function withdrawalAmount(s) {
    const input = el("withdraw").value.trim();
    if (!input && s.debt) throw Error("Nhập số WETH muốn rút hoặc bấm Điền mức rút tối đa.");
    const requested = input ? amount("withdraw", 18) : s.maxWithdraw;
    if (!requested || requested > s.maxWithdraw) throw Error("Số WETH rút phải lớn hơn 0 và trong hạn mức.");
    return requested;
  }

  function preview() {
    if (!snapshot) return;
    const s = snapshot;
    const lines = [];
    const step = nextStep(s)[1];
    if (step === "withdraw" && !s.debt) {
      try {
        el("preview").textContent = "Đã trả 100% dư nợ. Bạn có thể rút " +
          format(withdrawalAmount(s), 18) + " WETH.";
      } catch (error) {
        el("preview").textContent = errorText(error);
      }
      return;
    }
    if (step === "borrow" && !s.funds) {
      el("preview").textContent = "Hợp đồng có 0 USDC. Đổi sang ví quản trị và bấm Nạp vốn 20 USDC.";
      return;
    }
    try {
      if (el("price").value) {
        const p = amount("price");
        const adjusted = s.collateral * p * 8n;
        const debt = s.debt * wethUnit * 10n;
        let limit = 0n, repay = 0n, seized = 0n;
        if (adjusted < debt) {
          limit = adjusted * 100n > debt * 95n ? 50n : 100n;
          const debtLimit = s.debt * limit / 100n;
          const collateralLimit = s.collateral * p * 10000n / (wethUnit * 10500n);
          repay = debtLimit < collateralLimit ? debtLimit : collateralLimit;
          seized = repay * wethUnit * 10500n / (p * 10000n);
        }
        lines.push("Giá " + format(s.price) + " → " + format(p) + " USDC/WETH · HF dự kiến " +
          health(s.collateral, s.debt, p) + " · Giới hạn thanh lý " + limit + "%" +
          (repay && seized ? " · Trả " + format(repay) + " USDC · Nhận " + format(seized, 18) + " WETH" : ""));
      }
      if (el("repay").value) {
        const r = amount("repay");
        if (r <= s.debt) lines.push("Sau trả nợ · HF " + health(s.collateral, s.debt - r, s.price) +
          " · Có thể rút " + format(withdrawable(s.collateral, s.debt - r, s.price), 18) + " WETH");
      }
      if (el("withdraw").value) {
        const r = amount("withdraw", 18);
        if (r <= s.maxWithdraw) lines.push("HF sau rút " + health(s.collateral - r, s.debt, s.price));
      }
      if (el("debt").value) {
        const requested = amount("debt");
        const problem = borrowProblem(s, requested);
        lines.push(problem || "HF sau khoản vay đề xuất " + health(s.collateral, s.debt + requested, s.price));
      }
      el("preview").textContent = lines.join(" | ");
    } catch {
      el("preview").textContent = "Kiểm tra số lượng và dấu thập phân.";
    }
  }

  function withdrawable(c, d, p) {
    const divisor = p * 8n;
    const keep = (d * wethUnit * 10n + divisor - 1n) / divisor;
    return keep >= c ? 0n : c - keep;
  }

  function render() {
    const role = profile();
    const pending = history.find(tx => tx.state === "Đang chờ xác nhận");
    el("replacement").hidden = !pending;
    el("config").querySelector("[type=submit]").disabled = busy || !!pending;
    const ready = network === chain && !busy && !history.some(tx => tx.state === "Đang chờ xác nhận");
    el("account").textContent = account
      ? (names[role] || "Ví ngoài cấu hình") + " · " + account + (network === chain ? "" : " · Chuyển sang Ethereum Sepolia")
      : "Chưa kết nối ví";
    for (const b of buttons) {
      const action = b.dataset.demoAction;
      const s = snapshot;
      const mainAction = ["deposit","borrow","setPrice","liquidate"].includes(action);
      const next = s && nextStep(s)[1];
      const stepAllows = !mainAction || action === next;
      const settlementAction = ["repay","withdraw"].includes(action);
      const canSettle = !settlementAction || selectedStage === "settlement" ||
        (s?.debt && next === "setPrice");
      b.disabled = !stepAllows || !canSettle || !ready || role !== roles[action] || !s ||
        (["repay", "liquidate"].includes(action) && !s.debt) ||
        (action === "borrow" && !s.funds) || (action === "liquidate" && !s.repaid) || (action === "withdraw" && !s.maxWithdraw);
    }
    const failedDeploy = history.some(tx => tx.action === "deploy" &&
      ["Thất bại", "Đã thay thế bằng giao dịch khác"].includes(tx.state));
    el("deploy").disabled = !ready || role !== "admin" || (!!config.contract && !failedDeploy);
    el("half").disabled = el("full").disabled = busy || !snapshot?.debt || selectedStage === "settlement";
    el("contract-link").hidden = !config.contract;
    if (config.contract) el("contract-link").href = explorer + "address/" + config.contract;
    if (!snapshot) {
      el("stage").textContent = config.contract ? "Đang chờ dữ liệu hợp đồng" : "Thiết lập hợp đồng để bắt đầu";
      el("position").replaceChildren();
      el("preview").textContent = "";
      renderHistory();
      return;
    }
    const s = snapshot;
    const [step, action] = nextStep(s);
    el("stage").textContent = step + " · Người ký " + names[roles[action]] + " " + config[roles[action]];
    const limit = borrowLimit(s);
    const entries = [
      ["Giá thử nghiệm", format(s.price) + " USDC/WETH"],
      ["HF", health(s.collateral, s.debt, s.price)],
      ["WETH thế chấp", format(s.collateral, 18)],
      ["Dư nợ USDC", format(s.debt)],
      ["Giá tới hạn", s.collateral && s.debt ? format(s.debt * wethUnit * 10n / (s.collateral * 8n)) : "—"],
      ["Hạn mức theo thế chấp", format(limit) + " USDC"],
      ["Có thể vay ngay", format(limit < s.funds ? limit : s.funds) + " USDC"],
      ["Có thể rút", format(s.maxWithdraw, 18) + " WETH"],
      ["Thanh lý hiện tại", format(s.repaid) + " USDC → " + format(s.seized, 18) + " WETH"],
      ["Vốn khả dụng", format(s.funds) + " USDC"]
    ];
    el("position").replaceChildren(...entries.map(([key, value]) => {
      const div = document.createElement("div");
      const dt = document.createElement("dt");
      const dd = document.createElement("dd");
      dt.textContent = key;
      dd.textContent = value;
      div.append(dt, dd);
      return div;
    }));
    el("withdraw").placeholder = s.debt ? "Nhập số WETH muốn rút" : "Để trống để rút toàn bộ";
    preview();
    renderHistory();
  }

  async function refresh() {
    if (!config.contract) return render();
    const version = ++revision;
    const c = lending();
    const borrower = config.borrower;
    snapshot = null;
    const blockTag = await readProvider.send("eth_blockNumber", []);
    const at = { blockTag };
    const [position, price, maxWithdraw, quote, funds, admin, collateralToken, debtToken] = await Promise.all([
      c.positions(borrower,at), c.price(at), c.maxWithdraw(borrower,at), c.liquidationQuote(borrower,at),
      token(usdc).balanceOf(c.target,at), c.admin(at), c.weth(at), c.usdc(at)
    ]);
    if (version !== revision) return;
    if (admin !== config.admin || collateralToken !== config.weth || debtToken !== usdc)
      throw Error("Địa chỉ token hoặc quản trị khác với cấu hình hợp đồng.");
    snapshot = {collateral: position[0], debt: position[1], price, maxWithdraw,
      repaid: quote[0], seized: quote[1], funds};
    render();
  }

  function setConfig(next) {
    const valid = {};
    for (const key of keys) valid[key] = next[key] ? ethers.getAddress(next[key].trim().toLowerCase()) : "";
    if (keys.slice(0, 4).some(key => !valid[key] || valid[key] === ethers.ZeroAddress) ||
      new Set([valid.borrower, valid.admin, valid.liquidator]).size !== 3)
      throw Error("Nhập WETH và ba địa chỉ ví khác nhau.");
    revision++;
    config = valid;
    for (const key of keys) el("config").elements.namedItem(key).value = config[key];
    localStorage.setItem("sepolia-config", JSON.stringify(config));
    history = config.contract ? JSON.parse(localStorage.getItem(storageKey()) || "[]") : [];
    selectedStage = [...history].reverse().find(tx =>
      tx.state === "Thành công" && ["deposit", "liquidate"].includes(tx.action))?.action === "liquidate"
      ? "settlement" : "";
    snapshot = null;
    render();
  }

  async function wallet(connect = false, choose = false) {
    const provider = window.ethereum;
    if (!provider) throw Error("Mở dashboard trên trình duyệt có MetaMask.");
    const version = ++walletRevision;
    if (choose) await provider.request({method:"wallet_requestPermissions", params:[{eth_accounts:{}}]});
    const [wallets, chainId] = await Promise.all([
      provider.request({method:connect ? "eth_requestAccounts" : "eth_accounts"}),
      provider.request({method:"eth_chainId"})
    ]);
    if (version !== walletRevision || (!connect && sessionStorage.getItem("sepolia-logout"))) return;
    account = wallets[0] ? ethers.getAddress(wallets[0]) : null;
    network = chainId;
    if (connect) sessionStorage.removeItem("sepolia-logout");
    render();
  }

  async function signerFor(role) {
    await wallet();
    if (network !== chain || profile() !== role || sessionStorage.getItem("sepolia-logout"))
      throw Error("Kết nối đúng ví " + names[role] + " trên Ethereum Sepolia.");
    return new ethers.BrowserProvider(window.ethereum).getSigner(account);
  }

  async function accept(tx, receipt) {
    tx.state = receipt.status === 1 ? "Thành công" : "Thất bại";
    fillReceiptData(tx, receipt);
    if (successful(tx) && tx.action === "deposit") {
      const block = await readProvider.getBlock(receipt.blockNumber).catch(() => null);
      if (block) tx.confirmedAt = new Date(block.timestamp * 1000).toISOString();
    }
    if (receipt.status === 1 && tx.action === "liquidate") selectedStage = "settlement";
    if (receipt.status === 1 && tx.action === "deposit") {
      selectedStage = "";
      el("withdraw").value = "";
    }
    saveHistory();
    if (tx.action !== "deploy" || receipt.status === 1) await refresh();
  }

  async function track(sent, action, signingAddress, metadata = {}) {
    const tx = {...metadata, hash:sent.hash, signer:signingAddress, nonce:sent.nonce, to:sent.to, data:sent.data, action, state:"Đang chờ xác nhận"};
    history.push(tx);
    if (config.contract) saveHistory();
    status("Giao dịch đã gửi. Đang chờ xác nhận.");
    render();
    let receipt;
    try {
      receipt = await sent.wait(1, 90_000);
    } catch (error) {
      if (error.code === "TRANSACTION_REPLACED") {
        tx.hash = error.replacement.hash;
        if (!error.cancelled) receipt = error.receipt;
        else tx.state = "Đã thay thế bằng giao dịch khác";
      } else if (error.receipt) receipt = error.receipt;
      else throw error;
    }
    if (receipt) await accept(tx, receipt);
    if (!receipt && config.contract) saveHistory();
    status(receipt?.status === 1 ? "Giao dịch đã xác nhận." : tx.state);
    return {tx, receipt};
  }

  async function execute(action) {
    const s = await signerFor(roles[action]);
    const signer = await s.getAddress();
    const c = lending(s);
    const displayed = snapshot;
    await refresh();
    if (action === "borrow") {
      const problem = borrowProblem(snapshot, amount("debt"));
      if (problem) throw Error(problem);
    }
    if (action === "withdraw") withdrawalAmount(snapshot);
    if (action === "fund" && await token(usdc).balanceOf(signer) < 20_000000n)
      throw Error("Ví quản trị cần ít nhất 20 Circle USDC trên Ethereum Sepolia để nạp vốn.");
    if (action === "liquidate" && (!snapshot.repaid || snapshot.repaid !== displayed?.repaid ||
        snapshot.seized !== displayed?.seized)) throw Error("Báo giá thanh lý đã đổi. Kiểm tra số tiền và bấm lại.");
    const operations = {
      deposit: () => c.deposit(amount("collateral",18)), borrow: () => c.borrow(amount("debt")),
      setPrice: () => c.setPrice(amount("price")), repay: () => c.repay(amount("repay")),
      withdraw: () => c.withdraw(withdrawalAmount(snapshot)),
      liquidate: () => c.liquidate(config.borrower, snapshot.repaid, snapshot.seized),
      fund: () => token(usdc,s).transfer(config.contract,20_000000n),
      approveWeth: () => token(config.weth,s).approve(config.contract,20_000000_000000_000n),
      approveRepay: () => token(usdc,s).approve(config.contract,10_000000n),
      approveLiquidate: () => token(usdc,s).approve(config.contract,30_000000n)
    };
    status("Chờ ví " + names[roles[action]] + " ký " + labels[action] + ".");
    const metadata = {};
    if (action === "deposit") metadata.opensRun = !snapshot.debt && !snapshot.collateral;
    if (action === "setPrice") metadata.setupPrice = !snapshot.debt && !snapshot.collateral;
    if (action === "liquidate") {
      const {collateral, debt, price} = snapshot;
      metadata.scenario = collateral * price * 8000n > debt * wethUnit * 9500n ? 50 : 100;
    }
    await track(await operations[action](), action, signer, metadata);
  }

  async function deploy() {
    const signer = await signerFor("admin");
    const decimals = await Promise.all([token(config.weth).decimals(), token(usdc).decimals()]);
    if (decimals[0] !== 18n || decimals[1] !== 6n) throw Error("WETH phải có 18 và USDC phải có 6 chữ số thập phân.");
    const factory = new ethers.ContractFactory(artifact.abi, artifact.bytecode, signer);
    status("Chờ ví quản trị ký triển khai trên Ethereum Sepolia.");
    const deployed = await factory.deploy(config.weth, usdc, config.admin, initialPrice);
    setConfig({...config, contract:await deployed.getAddress()});
    await track(deployed.deploymentTransaction(), "deploy", config.admin);
  }

  function suggest() {
    if (!snapshot?.debt || !snapshot.collateral) throw Error("Mở vị thế để tính giá kịch bản.");
    const divisor = snapshot.collateral * 80n;
    const price = (target * snapshot.debt * wethUnit + divisor / 2n) / divisor;
    if (!price) throw Error("Giá tính được nhỏ hơn một micro-USDC.");
    el("price").value = format(price);
    preview();
  }

  function task(fn) {
    return async () => {
      if (busy) return;
      busy = true;
      render();
      try { await fn(); } catch (error) { status(errorText(error)); }
      finally { busy = false; render(); }
    };
  }

  async function recoverReplacement() {
    const tx = history.find(entry => entry.state === "Đang chờ xác nhận");
    const hash = el("replacement-hash").value.trim();
    if (!tx || !/^0x[0-9a-f]{64}$/i.test(hash)) throw Error("Nhập hash thay thế từ MetaMask hoặc Etherscan.");
    const [replacement, receipt] = await Promise.all([
      readProvider.getTransaction(hash), readProvider.getTransactionReceipt(hash)
    ]);
    if (!replacement || !receipt || replacement.from !== tx.signer || replacement.nonce !== tx.nonce)
      throw Error("Cần giao dịch đã xác nhận, cùng người gửi và cùng nonce.");
    tx.hash = hash;
    if (replacement.to !== tx.to || replacement.data !== tx.data) {
      tx.state = "Đã thay thế bằng giao dịch khác";
      saveHistory();
      status("Đã đối chiếu giao dịch thay thế.");
      return;
    }
    await accept(tx, receipt);
    status(tx.state);
  }

  async function poll() {
    if (busy || !config.contract) return;
    const tx = history.find(entry => entry.state === "Đang chờ xác nhận");
    if (!tx) return;
    const scope = storageKey();
    const hash = tx.hash;
    const receipt = await readProvider.getTransactionReceipt(hash);
    if (!receipt || busy || storageKey() !== scope || !history.includes(tx) ||
        tx.state !== "Đang chờ xác nhận" || tx.hash !== hash) return;
    busy = true;
    render();
    try {
      await accept(tx, receipt);
      status(tx.state);
    } finally {
      busy = false;
      render();
    }
  }

  el("tab").addEventListener("click", async () => {
    if (active) return;
    active = true;
    try {
      await new Promise((resolve,reject) => {
        const script = document.createElement("script");
        script.src = "ethers.umd.min.js";
        script.onload = resolve;
        script.onerror = () => reject(Error("Thiếu thư viện ví. Xem hướng dẫn build demo trong README."));
        document.head.append(script);
      });
      const response = await fetch("sepolia-artifact.json");
      if (!response.ok) throw Error("Thiếu ABI hợp đồng. Xem hướng dẫn build demo trong README.");
      artifact = await response.json();
      readProvider = new ethers.JsonRpcProvider(rpc, {name:"sepolia",chainId:11155111}, {staticNetwork:true});
      for (const key of keys) el("config").elements.namedItem(key).value = config[key] || "";
      if (config.weth) setConfig(config);
      el("connect").onclick = task(() => wallet(true));
      el("switch").onclick = task(() => wallet(true, true));
      el("logout").onclick = async () => {
        walletRevision++;
        account = null;
        sessionStorage.setItem("sepolia-logout","1");
        render();
        status("Đã ngắt kết nối với dashboard.");
        await window.ethereum?.request({method:"wallet_revokePermissions",params:[{eth_accounts:{}}]}).catch(() => {});
      };
      el("config").onsubmit = event => {
        event.preventDefault();
        task(async () => { setConfig(Object.fromEntries(new FormData(event.target))); await refresh(); })();
      };
      el("deploy").onclick = task(deploy);
      el("refresh").onclick = task(refresh);
      el("history-toggle").onclick = () => {
        const open = el("history").hidden;
        el("history").hidden = !open;
        el("history-toggle").setAttribute("aria-expanded", String(open));
        el("history-toggle").textContent = open ? "Ẩn lịch sử" : "Lịch sử";
        if (open) {
          renderHistory();
          loadHistoryDetails().catch(error => status(errorText(error)));
        }
      };
      el("recover").onclick = task(recoverReplacement);
      for (const button of buttons) button.onclick = task(() => execute(button.dataset.demoAction));
      el("half").onclick = task(() => { target = 96n; suggest(); });
      el("full").onclick = task(() => { target = 90n; suggest(); });
      el("suggest").onclick = task(suggest);
      el("reset").onclick = task(() => { el("price").value = format(initialPrice); preview(); });
      el("repay-all").onclick = () => { if (snapshot) el("repay").value = format(snapshot.debt); preview(); };
      el("withdraw-max").onclick = () => { if (snapshot) el("withdraw").value = format(snapshot.maxWithdraw,18); preview(); };
      for (const id of ["price","repay","withdraw","debt"]) el(id).addEventListener("input",preview);
      for (const event of ["accountsChanged","chainChanged"]) window.ethereum?.on(event, () => {
        if (!sessionStorage.getItem("sepolia-logout")) wallet().catch(error => status(errorText(error)));
      });
      setInterval(() => poll().catch(error => status(errorText(error))), 5000);
      render();
      if (!history.some(tx => tx.state === "Đang chờ xác nhận")) await refresh();
    } catch (error) { status(errorText(error)); }
  });
})();
