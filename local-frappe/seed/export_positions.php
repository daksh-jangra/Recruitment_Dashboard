<?php
/**
 * Prints the plugin's positions (SQF_Config::jobs()) as JSON, so the
 * dashboard's Job Openings are created from the same list the form uses.
 * Run inside the local WordPress container (see setup-site.sh); reads the
 * plugin file only, does not load WordPress or touch the database.
 */
define( 'ABSPATH', '/' );
require '/var/www/html/wp-content/plugins/sqf-application-form/includes/class-sqf-config.php';

$out = array();
foreach ( SQF_Config::jobs() as $id => $job ) {
	$out[] = array(
		'post_id'  => $id,
		'title'    => $job['title'],
		'category' => $job['category'],
		'open'     => (bool) $job['open'],
	);
}
echo json_encode( $out, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE ), "\n";
