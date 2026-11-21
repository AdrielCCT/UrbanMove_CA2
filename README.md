# UrbanMove Taxi Services – Blockchain Booking & Payment Prototype

CA2 – Robust Blockchain Solutions for UrbanMove Taxi Services.

**Student:** `Adriel Kampa de Gois – STUDENT ID 2024378`

**Lecturer:** `Dr. Muhammad Iqbal`

## This repo's content

| Path | Description |


| `contracts/UrbanMoveTaxi.sol` | Solidity smart contract (verifying drivers, handling escrow fares, life-cycle for a ride, ride cancellation rules, claim of payment after time out) |

| `scripts/run_ganache.sh` | Shell script for Ganache Local Blockchain (deterministic accounts, ChainID: 1337) |

| `scripts/deploy_and_demo.py` | Python (web3.py) script for compiling and deploying the contract and executing scenarios. All output prints |

| `scripts/run_demo.sh` | Shell script that creates a new environment, installs requirements, and executes the demo. |

| `docs/` | Assignment documentation |

## Summary of Design

* **Escrowing Funds:** Passenger’s ride payment is locked when booking the ride.

* **Authorized Drivers Only:** Drivers are whitelisted on the UrbanMove smart contract after vetting/license checking off-chain.

* **Stateful Flow:** `Requested -> Accepted -> InProgress -> DriverCompleted -> Paid (or Cancelled)`

* **Payment Release:** Ride passenger verifies ride completion or the driver is allowed to claim ride fare after one hour of ride completion confirmation time window.

* **Cancellations:** If passenger requests cancellation before a ride is accepted by the driver, a full ride fare refund is issued to the passenger. Once accepted, the driver is allowed to charge the passenger a cancellation fee of 10% of the total fare. In cases of ride cancellation by the driver, full refund to the passenger is required.

* **Design for GDPR Article 25 (Privacy):** There is no personally identifiable information (e.g. Names, phone number or location) recorded on-chain. Only personally identifiable ride information as a hashed version is on-chain. All off-chain databases containing personally identifiable information will have data erasure policies.

* **Security:** Use of Access Control for On-Chain smart contracts (`onlyAdmin`, check passenger / driver, state-of-the-art check-effect-interactions before ether release, emit ride-related events for post-ride audits)