#!/usr/bin/env python3
# Adds per-install device rows to a live FusionPBX linphone provision/template.php, keeping every local block.
# Usage: patch_template.py <in> <out>. Fails (exit 1) if an anchor is missing or the patch is already there.
import sys
src = open(sys.argv[1]).read()
if "an_device_row_for_instance" in src:
    sys.exit("already patched")
def once(s, old, new):
    if s.count(old) != 1:
        sys.exit(f"anchor not found exactly once: {old[:70]!r}")
    return s.replace(old, new)
s = once(src, "linphone_devices.upload_secret from v_extensions, linphone_devices where linphone_devices.provisioning_secret = :token",
         "linphone_devices.upload_secret, linphone_devices.provisioning_secret from v_extensions, linphone_devices where linphone_devices.provisioning_secret = :token")
s = once(s, """$extension = $database->select($sql, $parameters, 'row');
unset($parameters);

if(!$extension) {
  http_response_code(401);
  echo "unauthorized";
  die();
}
""", """$extension = $database->select($sql, $parameters, 'row');
unset($parameters);

if(!$extension) {
  http_response_code(401);
  echo "unauthorized";
  die();
}

// Per-install device rows (2026-12-25). A provisioning link belongs to one device row, but people reuse one link
// on several phones, and then every phone shares that row: its log upload, voicemail and file upload tokens, its
// name and user agent. Our apps send their +sip.instance as X-AN-Instance. The first install that sends one claims
// the row; any other install gets its own row under the same extension (same profile) and provisions with that
// row's link from then on; the same install coming back reuses its row. Requests without the header (desktop,
// stock Linphone, older app builds) keep the shared row. Any failure keeps the shared row.
$an_device_select = $sql;
$an_token = $extension['provisioning_secret'];
$an_instance = strtolower(trim($_SERVER['HTTP_X_AN_INSTANCE'] ?? ''));
if (preg_match('/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/', $an_instance)) {
  $an_own_row = an_device_row_for_instance($database, $an_device_select, $extension, $an_instance);
  if ($an_own_row) {
    $extension = $an_own_row;
    $an_token = $an_own_row['provisioning_secret'];
  }
}
an_device_touch($database, $extension['device_uuid']);
""")
n = s.count(".$_GET['token'];")
if n < 1:
    sys.exit("no token uses to switch")
s = s.replace(".$_GET['token'];", ".$an_token;")
s = s.rstrip("\n")
if s.endswith("?>"):
    sys.exit("file ends with ?>, refusing")
s += r"""

// Per-install device rows: returns the row this install should use, or null to keep $extension.
function an_device_row_for_instance($database, $device_select, $extension, $instance) {
  try {
    return an_device_row_for_instance_unsafe($database, $device_select, $extension, $instance);
  } catch (Throwable $e) {
    return null;
  }
}

function an_device_row_for_instance_unsafe($database, $device_select, $extension, $instance) {
  $device_uuid = $extension['device_uuid'];
  $current = $database->select("select instance_uuid, parent_device_uuid from linphone_devices where device_uuid = :device_uuid", array('device_uuid' => $device_uuid), 'row');
  if (!is_array($current)) return null; // columns missing (schema not upgraded) or row gone
  if (empty($current['instance_uuid'])) {
    // first install that says who it is: claim the row (only if nobody claimed it meanwhile)
    $database->execute("update linphone_devices set instance_uuid = :instance_uuid where device_uuid = :device_uuid and instance_uuid is null", array('instance_uuid' => $instance, 'device_uuid' => $device_uuid));
    $claimed = $database->select("select instance_uuid from linphone_devices where device_uuid = :device_uuid", array('device_uuid' => $device_uuid), 'column');
    if ($claimed === $instance) return null;
  } elseif (strtolower($current['instance_uuid']) === $instance) {
    return null;
  }

  // another install on the same link: reuse the row it got before, or make one
  $parameters = array('instance_uuid' => $instance, 'extension_uuid' => $extension['extension_uuid'], 'domain_uuid' => $extension['domain_uuid']);
  $secret = $database->select("select provisioning_secret from linphone_devices where instance_uuid = :instance_uuid and extension_uuid = :extension_uuid and domain_uuid = :domain_uuid", $parameters, 'column');
  if (empty($secret)) {
    $new_uuid = uuid();
    $secret = generate_password(20, 3);
    $name = trim(($extension['device_name'] ?? '') . " (" . substr($instance, 0, 8) . ")");
    $inserted = false;
    for ($attempt = 0; $attempt < 3 && !$inserted; $attempt++) {
      $inserted = $database->execute("insert into linphone_devices (device_uuid, provisioning_secret, upload_secret, name, domain_uuid, extension_uuid, user_agent, instance_uuid, parent_device_uuid) values (:device_uuid, :provisioning_secret, :upload_secret, :name, :domain_uuid, :extension_uuid, :user_agent, :instance_uuid, :parent_device_uuid)", array(
        'device_uuid' => $new_uuid, 'provisioning_secret' => $secret, 'upload_secret' => bin2hex(random_bytes(16)),
        'name' => $name, 'domain_uuid' => $extension['domain_uuid'], 'extension_uuid' => $extension['extension_uuid'],
        'user_agent' => $_SERVER['HTTP_USER_AGENT'] ?? '', 'instance_uuid' => $instance, 'parent_device_uuid' => $device_uuid)) !== false;
    }
    if (!$inserted) return null; // keep the shared row rather than fail provisioning
    // same profile as the row it came from
    $database->execute("insert into linphone_profile_devices (device_uuid, domain_uuid, profile) select :new_uuid, domain_uuid, profile from linphone_profile_devices where device_uuid = :device_uuid",
      array('new_uuid' => $new_uuid, 'device_uuid' => $device_uuid));
  }
  $row = $database->select($device_select, array('token' => $secret), 'row');
  return is_array($row) ? $row : null;
}

// Remembers when a row last fetched its config, so rows of uninstalled apps can be cleaned up later.
function an_device_touch($database, $device_uuid) {
  try {
    $database->execute("update linphone_devices set last_fetch = now() where device_uuid = :device_uuid", array('device_uuid' => $device_uuid));
  } catch (Throwable $e) {
  }
}
"""
open(sys.argv[2], "w").write(s)
print(f"ok, {n} token uses switched")
