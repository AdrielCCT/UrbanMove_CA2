"""
Compiles contracts/UrbanMoveTaxi.sol, deploys it to a local Ganache chain
and runs every scenario of the booking / payment life-cycle.
"""
import json
import os
import re
import sys
from pathlib import Path

from web3 import Web3
from web3.logs import DISCARD

ROOT = Path(__file__).resolve().parent.parent
SOL_FILE = ROOT / "contracts" / "UrbanMoveTaxi.sol"
RPC_URL = os.environ.get("RPC_URL", "http://127.0.0.1:8545")
GAS = 500_000
STATUS = ["Requested", "Accepted", "InProgress", "DriverCompleted", "Paid", "Cancelled"]


# ------------------------------------------------------------------ helpers

def compile_contract():
    """
    This function is used to compile the Solidity contract.
    The py-solc-x library is utilized because the compiler version 0.8.24 must be automatically installed if it is missing.
    """
    artifact = os.environ.get("UM_ARTIFACT")  # Optional pre-compiled {abi, bytecode} parameter is checked.
    if artifact:
        data = json.loads(Path(artifact).read_text())
        return data["abi"], data["bytecode"]

    import solcx
    solcx.install_solc("0.8.24")
    out = solcx.compile_files(
        [str(SOL_FILE)],
        output_values=["abi", "bin"],
        solc_version="0.8.24",
        evm_version="paris",
        optimize=True,
    )
    _, iface = next(iter(out.items()))
    return iface["abi"], iface["bin"]


def banner(text):
    """
    This function prints a formatted section banner to organize the terminal output.
    """
    print("\n" + "=" * 70)
    print(text)
    print("=" * 70)


def eth(w3, wei):
    """
    This function converts wei values into formatted ether strings for readability.
    """
    return f"{w3.from_wei(wei, 'ether'):.4f} ETH"


def revert_reason(exc):
    """
    This function extracts the human-readable require message from a transaction exception because error details must be displayed clearly.
    """
    text = str(exc)
    for pattern in (r"revert ([^'\"\\\n]+)", r"execution reverted: ([^'\"\\\n]+)"):
        m = re.search(pattern, text)
        if m:
            return m.group(1).strip()
    return text[:120]


def send(w3, contract, label, fn, sender, value=0, show_events=True):
    """
    This function simulates a transaction call before broadcasting it to the network.
    The simulation is executed because contract rejections and revert reasons must be caught and logged safely.
    """
    try:
        fn.call({"from": sender, "value": value})
    except Exception as exc:  # The transaction is rejected by the smart contract.
        reason = revert_reason(exc)
        print(f"[REVERT - expected] {label}\n       reason: {reason}")
        return None

    tx = fn.transact({"from": sender, "value": value, "gas": GAS})
    rcpt = w3.eth.wait_for_transaction_receipt(tx)
    print(f"[ OK ] {label}  (tx {tx.hex()[:12]}..., gas used {rcpt.gasUsed})")
    if show_events:
        for ev in contract.events:
            for e in ev().process_receipt(rcpt, errors=DISCARD):
                args = {k: (v.hex() if isinstance(v, bytes) else v) for k, v in e["args"].items()}
                print(f"       event {e['event']}: {args}")
    return rcpt


def show_booking(contract, bid):
    """
    This function retrieves and prints the current status and details of a specific booking.
    """
    p, d, fare, h, st = contract.functions.getBooking(bid).call()
    print(f"       booking #{bid}: status={STATUS[st]}, escrow={fare} wei, journeyHash={h.hex()[:18]}...")


def bal(w3, a):
    """
    This function returns the current ether balance of a specified account address.
    """
    return w3.eth.get_balance(a)


# --------------------------------------------------------------------- main

def main():
    """
    This main execution function controls the deployment and runs all testing scenarios for the UrbanMove system.
    """
    w3 = Web3(Web3.HTTPProvider(RPC_URL))
    if not w3.is_connected():
        sys.exit("Cannot reach Ganache. Start it with ./scripts/run_ganache.sh")

    admin, passenger, driver, stranger, driver2 = w3.eth.accounts[:5]
    abi, bytecode = compile_contract()

    banner("SCENARIO 0 - Deploy contract (UrbanMove admin)")
    Contract = w3.eth.contract(abi=abi, bytecode=bytecode)
    tx = Contract.constructor().transact({"from": admin, "gas": 2_000_000})
    rcpt = w3.eth.wait_for_transaction_receipt(tx)
    taxi = w3.eth.contract(address=rcpt.contractAddress, abi=abi)
    print(f"Contract deployed at: {taxi.address}")
    print(f"Admin     : {admin}\nPassenger : {passenger}\nDriver    : {driver}")

    journey_hash = Web3.keccak(text="Dublin Airport|Trinity College|2026-11-10T10:00|salt-8f3a1c")
    fare = Web3.to_wei(1, "ether")

    banner("SCENARIO 1 - Driver verification (access control)")
    send(w3, taxi, "Stranger tries to verify a driver", taxi.functions.verifyDriver(driver), stranger)
    send(w3, taxi, "Admin verifies driver", taxi.functions.verifyDriver(driver), admin)
    print("       verifiedDrivers[driver] =", taxi.functions.verifiedDrivers(driver).call())
    send(w3, taxi, "Passenger books an UNVERIFIED driver",
         taxi.functions.requestRide(driver2, journey_hash), passenger, fare)

    banner("SCENARIO 2 - Happy path: request > accept > start > complete > pay")
    send(w3, taxi, "Passenger requests ride and locks 1 ETH in escrow",
         taxi.functions.requestRide(driver, journey_hash), passenger, fare)
    show_booking(taxi, 1)
    print("       contract balance:", eth(w3, bal(w3, taxi.address)))
    send(w3, taxi, "Stranger tries to accept the ride", taxi.functions.acceptRide(1), stranger)
    send(w3, taxi, "Driver accepts", taxi.functions.acceptRide(1), driver)
    send(w3, taxi, "Driver starts ride", taxi.functions.startRide(1), driver)
    send(w3, taxi, "Passenger tries to cancel after ride started", taxi.functions.cancelRide(1), passenger)
    send(w3, taxi, "Driver marks ride completed", taxi.functions.completeRide(1), driver)
    before = bal(w3, driver)
    send(w3, taxi, "Driver tries to claim payment too early", taxi.functions.claimPayment(1), driver)
    send(w3, taxi, "Passenger confirms arrival -> fare released", taxi.functions.confirmArrival(1), passenger)
    show_booking(taxi, 1)
    print(f"       driver balance change: +{eth(w3, bal(w3, driver) - before)}")
    print("       contract balance:", eth(w3, bal(w3, taxi.address)))
    send(w3, taxi, "Passenger tries to confirm twice (double payment)", taxi.functions.confirmArrival(1), passenger)

    banner("SCENARIO 3 - Passenger cancels before acceptance (full refund)")
    send(w3, taxi, "Passenger requests ride #2",
         taxi.functions.requestRide(driver, journey_hash), passenger, fare)
    send(w3, taxi, "Passenger cancels", taxi.functions.cancelRide(2), passenger)
    show_booking(taxi, 2)

    banner("SCENARIO 4 - Passenger cancels AFTER acceptance (10% fee to driver)")
    send(w3, taxi, "Passenger requests ride #3",
         taxi.functions.requestRide(driver, journey_hash), passenger, fare)
    send(w3, taxi, "Driver accepts ride #3", taxi.functions.acceptRide(3), driver)
    before = bal(w3, driver)
    send(w3, taxi, "Passenger cancels late", taxi.functions.cancelRide(3), passenger)
    print(f"       driver received cancellation fee: +{eth(w3, bal(w3, driver) - before)}")
    show_booking(taxi, 3)

    banner("SCENARIO 5 - Driver cancels (passenger fully refunded)")
    send(w3, taxi, "Passenger requests ride #4",
         taxi.functions.requestRide(driver, journey_hash), passenger, fare)
    send(w3, taxi, "Driver cancels", taxi.functions.cancelRide(4), driver)
    show_booking(taxi, 4)

    banner("SCENARIO 6 - Passenger silent: driver claims after 1 hour window")
    send(w3, taxi, "Passenger requests ride #5",
         taxi.functions.requestRide(driver, journey_hash), passenger, fare)
    send(w3, taxi, "Driver accepts", taxi.functions.acceptRide(5), driver)
    send(w3, taxi, "Driver starts", taxi.functions.startRide(5), driver)
    send(w3, taxi, "Driver completes", taxi.functions.completeRide(5), driver)
    send(w3, taxi, "Driver claims immediately (should fail)", taxi.functions.claimPayment(5), driver)
    w3.provider.make_request("evm_increaseTime", [3601])
    w3.provider.make_request("evm_mine", [])
    print("       ... Ganache clock advanced by 3601 seconds ...")
    send(w3, taxi, "Driver claims after window", taxi.functions.claimPayment(5), driver)
    show_booking(taxi, 5)

    banner("SCENARIO 7 - Revoked driver cannot be booked")
    send(w3, taxi, "Admin revokes driver", taxi.functions.revokeDriver(driver), admin)
    send(w3, taxi, "Passenger books revoked driver",
         taxi.functions.requestRide(driver, journey_hash), passenger, fare)

    banner("FINAL STATE")
    print("Total bookings :", taxi.functions.bookingCount().call())
    print("Contract balance:", eth(w3, bal(w3, taxi.address)), "(escrow empty = no funds stuck)")


if __name__ == "__main__":
    main()