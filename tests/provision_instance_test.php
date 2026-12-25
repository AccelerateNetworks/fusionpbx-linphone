<?php
// Run: php tests/provision_instance_test.php (needs pdo_sqlite). Checks the per-install device rows in provision/template.php.
// Unit test for an_device_row_for_instance with sqlite standing in for FusionPBX's database class.
class database {
  public $pdo;
  function __construct() { $this->pdo = new PDO('sqlite::memory:'); $this->pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION); }
  function execute($sql, $p = array()) { $st = $this->pdo->prepare($sql); $st->execute($p); return true; }
  function select($sql, $p = array(), $mode = 'all') { $st = $this->pdo->prepare($sql); $st->execute($p);
    if ($mode == 'row') { $r = $st->fetch(PDO::FETCH_ASSOC); return $r ?: false; }
    if ($mode == 'column') { $r = $st->fetchColumn(); return $r === false ? null : $r; }
    return $st->fetchAll(PDO::FETCH_ASSOC); }
}
function uuid() { return sprintf('%04x%04x-%04x-4%03x-8%03x-%04x%04x%04x', mt_rand(0,65535), mt_rand(0,65535), mt_rand(0,65535), mt_rand(0,4095), mt_rand(0,4095), mt_rand(0,65535), mt_rand(0,65535), mt_rand(0,65535)); }
function generate_password($n, $t) { return substr(bin2hex(random_bytes(16)), 0, $n); }
// load only the helper function from the template (the template itself runs a whole request)
$src = file_get_contents(__DIR__ . "/../provision/template.php");
eval(substr($src, strpos($src, "// Returns the device row this install should use")));
$db = new database;
$db->execute("create table v_extensions (extension_uuid text, domain_uuid text, extension text)");
$db->execute("create table linphone_devices (device_uuid text, name text, provisioning_secret text, domain_uuid text, extension_uuid text, user_agent text, upload_secret text unique, instance_uuid text, parent_device_uuid text, last_fetch text)");
$db->execute("create table linphone_profile_devices (device_uuid text, domain_uuid text, profile text)");
$db->execute("insert into v_extensions values ('E1','D1','101')");
$db->execute("insert into linphone_devices values ('P1','Front desk','TOKENP','D1','E1','ua','aaaa',null,null,null)");
$db->execute("insert into linphone_profile_devices values ('P1','D1','PROF1')");
$sel = "select v_extensions.*, linphone_devices.user_agent, linphone_devices.device_uuid, linphone_devices.name as device_name, linphone_devices.upload_secret, linphone_devices.provisioning_secret from v_extensions, linphone_devices where linphone_devices.provisioning_secret = :token and v_extensions.domain_uuid = linphone_devices.domain_uuid and v_extensions.extension_uuid = linphone_devices.extension_uuid";
$_SERVER['HTTP_USER_AGENT'] = 'Accelerate NetworksAndroid/6.2.11 (Pixel)';
$fail = 0;
function check($name, $ok) { global $fail; echo ($ok ? "PASS " : "FAIL ") . $name . "\n"; if (!$ok) $fail++; }
$A = '11111111-1111-4111-8111-111111111111'; $B = '22222222-2222-4222-8222-222222222222';
$row = $db->select($sel, array('token' => 'TOKENP'), 'row');
check("first install claims the shared row", an_device_row_for_instance($db, $sel, $row, $A) === null && $db->select("select instance_uuid from linphone_devices where device_uuid='P1'", array(), 'column') === $A);
$row = $db->select($sel, array('token' => 'TOKENP'), 'row');
check("same install again keeps the row", an_device_row_for_instance($db, $sel, $row, $A) === null);
$child = an_device_row_for_instance($db, $sel, $row, $B);
check("second install gets its own row", $child && $child['device_uuid'] !== 'P1' && $child['provisioning_secret'] !== 'TOKENP' && $child['upload_secret'] !== 'aaaa' && $child['extension_uuid'] === 'E1');
check("own row copies the profile", $db->select("select profile from linphone_profile_devices where device_uuid = :d", array('d' => $child['device_uuid']), 'column') === 'PROF1');
check("own row records parent and instance", $db->select("select parent_device_uuid || '|' || instance_uuid from linphone_devices where device_uuid = :d", array('d' => $child['device_uuid']), 'column') === "P1|$B");
$again = an_device_row_for_instance($db, $sel, $row, $B);
check("second install on the shared link again reuses its row (no new row)", $again && $again['device_uuid'] === $child['device_uuid'] && $db->select("select count(*) from linphone_devices", array(), 'column') == 2);
$own = $db->select($sel, array('token' => $child['provisioning_secret']), 'row');
check("second install on its own link keeps it", an_device_row_for_instance($db, $sel, $own, $B) === null);
// a server whose schema upgrade has not run yet: no instance_uuid column, so the shared row is kept
$old = new database;
$old->execute("create table v_extensions (extension_uuid text, domain_uuid text, extension text)");
$old->execute("create table linphone_devices (device_uuid text, name text, provisioning_secret text, domain_uuid text, extension_uuid text, user_agent text, upload_secret text unique)");
$old->execute("insert into v_extensions values ('E1','D1','101')");
$old->execute("insert into linphone_devices values ('P1','Front desk','TOKENP','D1','E1','ua','aaaa')");
$orow = $old->select($sel, array('token' => 'TOKENP'), 'row');
check("before the schema upgrade the shared row is kept, no error", $orow && an_device_row_for_instance($old, $sel, $orow, $B) === null);
echo $fail ? "FAILED $fail\n" : "ALL PASS\n";
exit($fail ? 1 : 0);
