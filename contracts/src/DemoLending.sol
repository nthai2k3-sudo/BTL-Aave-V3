// SPDX-License-Identifier: MIT
pragma solidity ^0.8.30;

interface IERC20 {
    function transfer(address to, uint256 amount) external returns (bool);
    function transferFrom(address from, address to, uint256 amount) external returns (bool);
}

contract DemoLending {
    uint256 private constant WETH_UNIT = 1e18;
    uint256 private constant BPS = 10_000;
    uint256 private constant BORROW_LTV = 7_000;
    uint256 private constant THRESHOLD = 8_000;
    uint256 private constant BONUS = 10_500;

    struct Position { uint128 collateral; uint128 debt; }

    IERC20 public immutable weth;
    IERC20 public immutable usdc;
    address public immutable admin;
    uint64 public price;
    mapping(address => Position) public positions;
    bool private entered;

    error InvalidAction();
    error UnsafePosition();
    error TransferFailed();
    error QuoteChanged();

    event PriceUpdated(uint64 previousPrice, uint64 newPrice);
    event Deposited(address indexed borrower, uint256 amount);
    event Borrowed(address indexed borrower, uint256 amount);
    event Repaid(address indexed borrower, uint256 amount);
    event Withdrawn(address indexed borrower, uint256 amount);
    event Liquidated(address indexed borrower, address indexed liquidator, uint256 repaid, uint256 seized);

    modifier nonReentrant() {
        if (entered) revert InvalidAction();
        entered = true;
        _;
        entered = false;
    }

    constructor(address weth_, address usdc_, address admin_, uint64 initialPrice) {
        if (weth_.code.length == 0 || usdc_.code.length == 0 || weth_ == usdc_
            || admin_ == address(0) || initialPrice == 0) revert InvalidAction();
        weth = IERC20(weth_);
        usdc = IERC20(usdc_);
        admin = admin_;
        price = initialPrice;
    }

    function setPrice(uint64 newPrice) external nonReentrant {
        if (msg.sender != admin || newPrice == 0) revert InvalidAction();
        emit PriceUpdated(price, newPrice);
        price = newPrice;
    }

    function deposit(uint128 amount) external nonReentrant {
        if (amount == 0) revert InvalidAction();
        positions[msg.sender].collateral += amount;
        transfer(weth, abi.encodeCall(IERC20.transferFrom, (msg.sender, address(this), amount)));
        emit Deposited(msg.sender, amount);
    }

    function borrow(uint128 amount) external nonReentrant {
        if (amount == 0) revert InvalidAction();
        Position storage p = positions[msg.sender];
        p.debt += amount;
        if (uint256(p.debt) * WETH_UNIT * BPS > uint256(p.collateral) * price * BORROW_LTV)
            revert UnsafePosition();
        transfer(usdc, abi.encodeCall(IERC20.transfer, (msg.sender, amount)));
        emit Borrowed(msg.sender, amount);
    }

    function repay(uint128 amount) external nonReentrant {
        Position storage p = positions[msg.sender];
        if (amount == 0 || amount > p.debt) revert InvalidAction();
        p.debt -= amount;
        transfer(usdc, abi.encodeCall(IERC20.transferFrom, (msg.sender, address(this), amount)));
        emit Repaid(msg.sender, amount);
    }

    function maxWithdraw(address borrower) public view returns (uint256) {
        Position memory p = positions[borrower];
        uint256 divisor = uint256(price) * THRESHOLD;
        uint256 required = (uint256(p.debt) * WETH_UNIT * BPS + divisor - 1) / divisor;
        return required >= p.collateral ? 0 : p.collateral - required;
    }

    function withdraw(uint128 amount) external nonReentrant {
        if (amount == 0 || amount > maxWithdraw(msg.sender)) revert UnsafePosition();
        positions[msg.sender].collateral -= amount;
        transfer(weth, abi.encodeCall(IERC20.transfer, (msg.sender, amount)));
        emit Withdrawn(msg.sender, amount);
    }

    function liquidationQuote(address borrower) public view returns (uint256 repaid, uint256 seized) {
        Position memory p = positions[borrower];
        uint256 adjusted = uint256(p.collateral) * price * THRESHOLD;
        uint256 debt = uint256(p.debt) * WETH_UNIT;
        if (adjusted >= debt * BPS) return (0, 0);
        uint256 limit = adjusted > debt * 9_500 ? p.debt / 2 : p.debt;
        uint256 collateralLimit = uint256(p.collateral) * price * BPS / (WETH_UNIT * BONUS);
        repaid = collateralLimit < limit ? collateralLimit : limit;
        seized = repaid * WETH_UNIT * BONUS / (uint256(price) * BPS);
        if (seized == 0) return (0, 0);
    }

    function liquidate(address borrower, uint256 expectedRepay, uint256 expectedSeized)
        external nonReentrant
    {
        if (borrower == msg.sender) revert InvalidAction();
        (uint256 repaid, uint256 seized) = liquidationQuote(borrower);
        if (repaid == 0) revert UnsafePosition();
        if (repaid != expectedRepay || seized != expectedSeized) revert QuoteChanged();
        Position storage p = positions[borrower];
        p.debt -= uint128(repaid);
        p.collateral -= uint128(seized);
        transfer(usdc, abi.encodeCall(IERC20.transferFrom, (msg.sender, address(this), repaid)));
        transfer(weth, abi.encodeCall(IERC20.transfer, (msg.sender, seized)));
        emit Liquidated(borrower, msg.sender, repaid, seized);
    }

    function transfer(IERC20 token, bytes memory data) private {
        (bool ok, bytes memory result) = address(token).call(data);
        if (!ok || (result.length != 0 && !abi.decode(result, (bool)))) revert TransferFailed();
    }
}
