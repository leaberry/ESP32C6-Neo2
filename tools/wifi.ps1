# Run with PowerShell 7 on Windows. Credentials go directly to the board over USB.
param(
    [Parameter(Mandatory)][ValidatePattern('^COM[0-9]+$')][string]$Port,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.IO.Ports
[System.Windows.Forms.Application]::EnableVisualStyles()

function Invoke-ReceiverCommand([string]$Command) {
    $link = [System.IO.Ports.SerialPort]::new($Port,115200)
    $link.ReadTimeout = 4000
    $link.WriteTimeout = 3000
    $link.Encoding = [Text.Encoding]::UTF8
    try {
        $link.Open()
        $link.DiscardInBuffer()
        $link.WriteLine("")
        $link.WriteLine("ADDRESS")
        $address = $link.ReadLine().Trim()
        if ($address -notmatch '^(home|joining|setup)( |$)') { throw 'Receiver not detected.' }
        if ($Command -eq 'ADDRESS') { return $address }
        $link.WriteLine($Command)
        return $link.ReadLine().Trim()
    } finally {
        $link.Dispose()
    }
}

function New-SetupControl([string]$Type,[string]$Caption,[int]$Top,[int]$Height) {
    $c = New-Object -TypeName "System.Windows.Forms.$Type"
    $c.Location = [Drawing.Point]::new(24,$Top)
    $c.Size = [Drawing.Size]::new(428,$Height)
    $c.Text = $Caption
    $dialog.Controls.Add($c)
    return $c
}

$dialog = [System.Windows.Forms.Form]::new()
$dialog.Text = "NeoLab | Home Wi-Fi"
$dialog.Font = [Drawing.Font]::new('Segoe UI',10)
$dialog.ClientSize = [Drawing.Size]::new(476,440)
$dialog.StartPosition = 'CenterScreen'
$dialog.FormBorderStyle = 'FixedDialog'
$dialog.AutoScaleMode = 'Dpi'
$dialog.MaximizeBox = $false
$dialog.BackColor = [Drawing.Color]::White
$title = New-SetupControl Label 'Connect NeoLab to home Wi-Fi' 20 40
$title.Font = [Drawing.Font]::new('Segoe UI',16,[Drawing.FontStyle]::Bold)
$null = New-SetupControl Label "Select a 2.4 GHz network or type its name. The password goes directly to the C6 over USB on $Port." 68 51
$null = New-SetupControl Label 'Network name' 128 24
$network = New-SetupControl ComboBox '' 154 32
$network.MaxLength = 32
$network.DropDownStyle = 'DropDown'
$null = New-SetupControl Label 'Wi-Fi password' 199 24
$password = New-SetupControl TextBox '' 224 32
$password.UseSystemPasswordChar = $true
$password.MaxLength = 63
$join = New-SetupControl Button 'Connect' 275 40
$join.BackColor = [Drawing.Color]::FromArgb(20,99,78)
$join.ForeColor = [Drawing.Color]::White
$join.FlatStyle = 'Flat'
$notice = New-SetupControl Label 'Use WPA2 or WPA3 Personal. You can close this window to cancel.' 335 92
$dialog.AcceptButton = $join
$timer = [System.Windows.Forms.Timer]::new()
$timer.Interval = 1500
$script:checks = 0

function Enable-SetupFields([bool]$Active) {
    $join.Enabled = $Active
    $network.Enabled = $Active
    $password.Enabled = $Active
}

$join.Add_Click({
    if ($join.Text -eq 'Done') { $dialog.Close(); return }
    if ([Text.Encoding]::UTF8.GetByteCount($network.Text) -notin (1..32) -or
        [Text.Encoding]::UTF8.GetByteCount($password.Text) -notin (8..63)) {
        $notice.Text = 'Use a network name of 1 to 32 bytes and a password of 8 to 63 bytes.'
        return
    }
    Enable-SetupFields $false
    $notice.Text = 'Sending to the C6…'
    $dialog.Refresh()
    try {
        $body = @{ssid=$network.Text;password=$password.Text} | ConvertTo-Json -Compress -EscapeHandling EscapeNonAscii
        $password.Clear()
        $result = Invoke-ReceiverCommand "JOIN $body"
        if ($result -ne 'OK') { throw 'Setup rejected.' }
        $notice.Text = 'Waiting for the router to assign an address. This can take about 25 seconds.'
        $script:checks = 0
        $timer.Start()
    } catch {
        $notice.Text = 'Could not start setup. Check the USB connection and try again.'
        Enable-SetupFields $true
    } finally {
        $body = $null
        $password.Clear()
    }
})
$timer.Add_Tick({
    $script:checks++
    try {
        $status = Invoke-ReceiverCommand 'ADDRESS'
        if ($script:checks -ge 2 -and $status -match '^home ([0-9.]+)$') {
            $ip = $Matches[1]
            $timer.Stop()
            $notice.Text = "Connected. Open http://$ip/ on home Wi-Fi. Sign in as admin."
            $login = Invoke-ReceiverCommand 'ADMIN'
            $password.Text = switch ($login) {
                'default' {
                    $notice.Text += ' Change the default password under Receiver.'
                    '0000'
                }
                'custom' { 'Use your existing dashboard password' }
                default { $login }
            }
            $password.UseSystemPasswordChar = $false
            $password.Enabled = $true
            $password.ReadOnly = $true
            $dialog.Controls | Where-Object Text -eq 'Wi-Fi password' | ForEach-Object { $_.Text = 'Dashboard password' }
            $join.Text = 'Done'
            $join.Enabled = $true
            return
        }
        if ($script:checks -ge 3 -and $status -match '^setup ') {
            $timer.Stop()
            $notice.Text = 'The C6 returned to setup. Check the network name, password and signal, then try again.'
            Enable-SetupFields $true
            return
        }
    } catch { }
    if ($script:checks -ge 25) {
        $timer.Stop()
        $notice.Text = 'No response from the receiver. Check USB and try again.'
        Enable-SetupFields $true
    }
})
try {
    $details = Invoke-ReceiverCommand 'SETTINGS' | ConvertFrom-Json
    foreach ($item in $details.networks) { $null = $network.Items.Add([string]$item) }
    if ($CheckOnly) {
        Write-Output "USB setup ready. Mode $($details.mode). Network count $($network.Items.Count)."
    } else {
        $dialog.Add_Shown({$dialog.Activate(); $null = $network.Focus()})
        $null = $dialog.ShowDialog()
    }
} finally {
    $timer.Dispose()
    $dialog.Dispose()
}
