# gxworks2-mcp: GX Simulator2 device bridge. Runs in 32-bit PowerShell because MX Component V4
# (ActProgType) is a 32-bit COM server. The connection type is FIXED to GX Simulator2
# (ActUnitType 0x30, shared memory): this script cannot reach a real PLC.
# Protocol (one line each way):
#   GET <dev>            -> "R <rc> <value>"
#   SET <dev> <int>      -> "R <rc> 0"
#   SNAP <unit> ...      -> "S <v1>,<v2>,..."  unit = B:<dev> (ReadDeviceBlock, 1 word = 16 bit
#                           points from <dev>) or G:<dev> (GetDevice); a failed unit gives E<rc>
#   WATCH <ms> <unit>... -> "W <samples> <elapsed_ms> <t>:<v1>,<v2>;<t>:..."  (only changes,
#                           t = ms since start; the first entry is the starting state)
#   QUIT
param([int]$Cpu = 0x208)
$ErrorActionPreference = "Stop"
try {
    $o = New-Object -ComObject ActProgType.ActProgType
} catch {
    [Console]::Out.WriteLine("OPEN -1 MX_Component_ActProgType_not_registered"); [Console]::Out.Flush(); exit 1
}
$o.ActUnitType = 0x30        # UNIT_SIMULATOR2  (never change: simulator only)
$o.ActProtocolType = 0x06    # PROTOCOL_SHAREDMEMORY
$o.ActCpuType = $Cpu
$rc = $o.Open()
[Console]::Out.WriteLine("OPEN $rc 0"); [Console]::Out.Flush()
if ($rc -ne 0) { exit 2 }

function Read-Units($units) {
    $vals = New-Object string[] $units.Count
    for ($i = 0; $i -lt $units.Count; $i++) {
        $u = $units[$i]
        $v = 0
        if ($u.StartsWith("B:")) {
            $r = $o.ReadDeviceBlock($u.Substring(2), 1, [ref]$v)
        } else {
            $r = $o.GetDevice($u.Substring(2), [ref]$v)
        }
        if ($r -ne 0) { $vals[$i] = "E$r" } else { $vals[$i] = "$v" }
    }
    return ($vals -join ",")
}

while ($true) {
    $line = [Console]::In.ReadLine()
    if ($line -eq $null) { break }
    $p = $line.Trim().Split(" ", [StringSplitOptions]::RemoveEmptyEntries)
    try {
        if ($p[0] -eq "GET") {
            $v = 0
            $r = $o.GetDevice($p[1], [ref]$v)
            [Console]::Out.WriteLine("R $r $v")
        } elseif ($p[0] -eq "SET") {
            $r = $o.SetDevice($p[1], [int]$p[2])
            [Console]::Out.WriteLine("R $r 0")
        } elseif ($p[0] -eq "SNAP") {
            $units = @($p[1..($p.Count - 1)])
            [Console]::Out.WriteLine("S " + (Read-Units $units))
        } elseif ($p[0] -eq "WATCH") {
            $ms = [int]$p[1]
            if ($ms -gt 60000) { $ms = 60000 }
            $units = @($p[2..($p.Count - 1)])
            $sw = [Diagnostics.Stopwatch]::StartNew()
            $last = $null
            $n = 0
            $sb = New-Object Text.StringBuilder
            while ($sw.ElapsedMilliseconds -lt $ms) {
                $t = $sw.ElapsedMilliseconds
                $cur = Read-Units $units
                $n++
                if ($cur -ne $last) {
                    if ($sb.Length -gt 0) { [void]$sb.Append(";") }
                    [void]$sb.Append("${t}:$cur")
                    $last = $cur
                }
            }
            [Console]::Out.WriteLine("W $n $($sw.ElapsedMilliseconds) " + $sb.ToString())
        } elseif ($p[0] -eq "QUIT") {
            break
        } else {
            [Console]::Out.WriteLine("R -2 0")
        }
    } catch {
        [Console]::Out.WriteLine("R -3 0")
    }
    [Console]::Out.Flush()
}
$o.Close() | Out-Null
