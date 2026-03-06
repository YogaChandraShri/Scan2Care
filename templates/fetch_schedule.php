<?php
// Connect to MySQL
$conn = new mysqli("localhost", "root", "", "scantocare");

// Check connection
if ($conn->connect_error) {
    die("Connection failed: " . $conn->connect_error);
}

// Query schedules
$result = $conn->query("SELECT user_name, date, time, scan_type FROM schedules ORDER BY date, time");

if ($result->num_rows > 0) {
    while($row = $result->fetch_assoc()) {
        echo "<tr>
                <td>{$row['user_name']}</td>
                <td>{$row['date']}</td>
                <td>{$row['time']}</td>
                <td>{$row['scan_type']}</td>
              </tr>";
    }
} else {
    echo "<tr><td colspan='4'>No schedules found</td></tr>";
}

$conn->close();
?>
