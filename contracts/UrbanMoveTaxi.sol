// SPDX-License-Identifier: MIT
pragma solidity ^0.8.19;

/**
 * @title  UrbanMoveTaxi
 * @notice This contract provides an escrow prototype for taxi booking and fare release. The system is designed to facilitate transactions between a passenger and a verified driver for UrbanMove Taxi Services.
 * @dev    The system is built with a Privacy by Design architecture because no names, phone numbers, or GPS coordinates are stored on the blockchain. A keccak256 hash of the journey details is recorded on the ledger. The real data is stored in the off-chain GDPR-compliant database of UrbanMove.
 */
contract UrbanMoveTaxi {
    // ---------------------------------------------------------------- types

    /**
     * This enum defines the status of the booking process.
     */
    enum Status {
        Requested,       // 0 - The passenger payment is held in the escrow.
        Accepted,        // 1 - The ride is accepted by a verified driver.
        InProgress,      // 2 - The journey is started.
        DriverCompleted, // 3 - The journey is marked as finished by the driver.
        Paid,            // 4 - The fare is released to the driver.
        Cancelled        // 5 - The booking is cancelled and the refund is processed.
    }

    struct Booking {
        address payable passenger;
        address payable driver;
        uint256 fare;            // The wei value is held in the escrow.
        bytes32 journeyHash;     // The hash of the off-chain journey data is stored.
        uint64  completedAt;     // The timestamp is recorded when the driver flags completion.
        Status  status;
    }

    // -------------------------------------------------------------- storage
    address public immutable admin;                  // The UrbanMove operator address is stored.
    uint256 public constant CANCEL_FEE_PERCENT = 10; // A fee is applied for late cancellations.
    uint256 public constant CONFIRMATION_WINDOW = 1 hours;

    uint256 public bookingCount;
    mapping(uint256 => Booking) private bookings;
    mapping(address => bool) public verifiedDrivers;

    // --------------------------------------------------------------- events
    event DriverVerified(address indexed driver);
    event DriverRevoked(address indexed driver);
    event RideRequested(uint256 indexed bookingId, address indexed passenger, address indexed driver, uint256 fare, bytes32 journeyHash);
    event RideAccepted(uint256 indexed bookingId, address indexed driver);
    event RideStarted(uint256 indexed bookingId);
    event RideCompleted(uint256 indexed bookingId, uint64 completedAt);
    event PaymentReleased(uint256 indexed bookingId, address indexed driver, uint256 amount);
    event RideCancelled(uint256 indexed bookingId, address indexed cancelledBy, uint256 refundToPassenger, uint256 feeToDriver);

    // ------------------------------------------------------------ modifiers
    modifier onlyAdmin() {
        require(msg.sender == admin, "Only UrbanMove admin");
        _;
    }

    modifier bookingExists(uint256 id) {
        require(id > 0 && id <= bookingCount, "Booking does not exist");
        _;
    }

    constructor() {
        admin = msg.sender;
    }

    // ------------------------------------------------- driver verification

    /**
     * This function is used to verify a driver. The status is updated by the admin.
     */
    function verifyDriver(address driver) external onlyAdmin {
        require(driver != address(0), "Invalid address");
        verifiedDrivers[driver] = true;
        emit DriverVerified(driver);
    }

    /**
     * This function is used to revoke a driver. The verification is removed by the admin.
     */
    function revokeDriver(address driver) external onlyAdmin {
        verifiedDrivers[driver] = false;
        emit DriverRevoked(driver);
    }
}
// ------------------------------------------------------- booking flow
    /// @notice Passenger books a verified driver and locks the fare in escrow.
    function requestRide(address payable driver, bytes32 journeyHash)
        external
        payable
        returns (uint256 id)
    {
        require(verifiedDrivers[driver], "Driver not verified");
        require(msg.value > 0, "Fare must be > 0");
        require(msg.sender != driver, "Passenger cannot be the driver");

        id = ++bookingCount;
        bookings[id] = Booking({
            passenger: payable(msg.sender),
            driver: driver,
            fare: msg.value,
            journeyHash: journeyHash,
            completedAt: 0,
            status: Status.Requested
        });

        emit RideRequested(id, msg.sender, driver, msg.value, journeyHash);
    }

    function acceptRide(uint256 id) external bookingExists(id) {
        Booking storage b = bookings[id];
        require(msg.sender == b.driver, "Only assigned driver");
        require(verifiedDrivers[msg.sender], "Driver no longer verified");
        require(b.status == Status.Requested, "Not in Requested state");

        b.status = Status.Accepted;
        emit RideAccepted(id, msg.sender);
    }

    function startRide(uint256 id) external bookingExists(id) {
        Booking storage b = bookings[id];
        require(msg.sender == b.driver, "Only assigned driver");
        require(b.status == Status.Accepted, "Not in Accepted state");

        b.status = Status.InProgress;
        emit RideStarted(id);
    }

    function completeRide(uint256 id) external bookingExists(id) {
        Booking storage b = bookings[id];
        require(msg.sender == b.driver, "Only assigned driver");
        require(b.status == Status.InProgress, "Ride not in progress");

        b.status = Status.DriverCompleted;
        b.completedAt = uint64(block.timestamp);
        emit RideCompleted(id, b.completedAt);
    }

    // -------------------------------------------------------------- views
    function getBooking(uint256 id)
        external
        view
        bookingExists(id)
        returns (
            address passenger,
            address driver,
            uint256 fare,
            bytes32 journeyHash,
            Status status
        )
    {
        Booking storage b = bookings[id];
        return (b.passenger, b.driver, b.fare, b.journeyHash, b.status);
    }
    /**
         * @notice This function is used by the passenger to confirm the arrival.
         * The escrow funds are released to the driver because the passenger has verified the completion of the ride.
         */
        function confirmArrival(uint256 id) external bookingExists(id) {
            Booking storage b = bookings[id];
            require(msg.sender == b.passenger, "Only passenger");
            require(b.status == Status.DriverCompleted, "Driver has not completed ride");
            _release(id, b);
        }

        /**
         * @notice This function allows the driver to claim the payment if the passenger remains inactive.
         * The funds are released after the confirmation window expires because the system must prevent locked escrows when passengers do not respond.
         */
        function claimPayment(uint256 id) external bookingExists(id) {
            Booking storage b = bookings[id];
            require(msg.sender == b.driver, "Only assigned driver");
            require(b.status == Status.DriverCompleted, "Driver has not completed ride");
            require(block.timestamp >= b.completedAt + CONFIRMATION_WINDOW, "Confirmation window still open");
            _release(id, b);
        }
        /**
             * @notice This function is used by the authorized parties to cancel a pending ride booking.
             * The cancellation rules are applied based on the actor and the current booking status:
             * - A full refund is issued to the passenger if the status is Requested.
             * - A refund minus a 10% late fee is issued to the passenger if the status is Accepted, and the fee is transferred to the driver.
             * - A full refund is issued to the passenger if the driver cancels during the Requested or Accepted status.
             * The cancellation is restricted because rides cannot be cancelled once the journey has started.
             */
            function cancelRide(uint256 id) external bookingExists(id) {
                Booking storage b = bookings[id];
                require(
                    b.status == Status.Requested || b.status == Status.Accepted,
                    "Cannot cancel at this stage"
                );
                require(msg.sender == b.passenger || msg.sender == b.driver, "Not a party to this booking");

                uint256 fee = 0;
                if (msg.sender == b.passenger && b.status == Status.Accepted) {
                    fee = (b.fare * CANCEL_FEE_PERCENT) / 100;
                }
                uint256 refund = b.fare - fee;

                // Checks-Effects-Interactions: The state variables are updated before the ether is transferred because reentrancy vulnerabilities must be prevented.
                b.status = Status.Cancelled;
                b.fare = 0;

                (bool okP, ) = b.passenger.call{value: refund}("");
                require(okP, "Refund failed");
                if (fee > 0) {
                    (bool okD, ) = b.driver.call{value: fee}("");
                    require(okD, "Fee transfer failed");
                }
                emit RideCancelled(id, msg.sender, refund, fee);
            }