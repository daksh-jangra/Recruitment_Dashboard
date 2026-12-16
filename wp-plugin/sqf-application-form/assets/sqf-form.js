/*
 * Sequoia Application Form — progressive enhancement only. Without this
 * script the form still works; the server enforces every rule.
 */
(function () {
	'use strict';

	var form = document.querySelector('.sqf-apply .sqf-form');
	document.documentElement.classList.add('sqf-js');

	// Shown inside the company careers page (2026-12-16): tell that page how
	// tall the form is, so it has no scrollbar of its own, and ask it to bring
	// the form into view when a new page loads (errors or confirmation). The
	// careers page checks that the message comes from this site.
	if (window.parent !== window && document.body.classList.contains('sqf-embedded')) {
		var lastHeight = 0;
		// Measure the form itself, not the whole document: theme styles and
		// hidden helpers can make the document taller than the form, and that
		// height would then feed back into the frame (2026-12-16).
		var sendHeight = function () {
			var box = document.querySelector('.sqf-apply') || document.body;
			var h = Math.ceil(box.getBoundingClientRect().bottom + window.pageYOffset + 32);
			if (h !== lastHeight) {
				lastHeight = h;
				window.parent.postMessage({ sqf: 'height', height: h }, '*');
			}
		};
		window.addEventListener('load', sendHeight);
		window.addEventListener('resize', sendHeight);
		if (window.ResizeObserver) { new ResizeObserver(sendHeight).observe(document.body); }
		setInterval(sendHeight, 1000);
		sendHeight();
		if (document.getElementById('sqf-error-summary') || document.querySelector('.sqf-confirmation, .sqf-done')) {
			window.parent.postMessage({ sqf: 'top' }, '*');
		}
	}

	var summary = document.getElementById('sqf-error-summary');
	if (summary) {
		summary.focus();
		// A plain #link scrolls the input to the top edge, hiding its label and
		// error message. Scroll the whole field into view, then focus the input.
		summary.addEventListener('click', function (e) {
			var link = e.target.closest('a[href^="#"]');
			var target = link && document.getElementById(link.getAttribute('href').slice(1));
			if (!target) { return; }
			e.preventDefault();
			var box = target.closest('.sqf-field') || target.closest('fieldset') || target;
			box.scrollIntoView({ block: 'start' });
			target.focus({ preventScroll: true });
		});
	}
	if (!form) {
		return;
	}

	var live = form.querySelector('[data-sqf-live]');
	function announce(text) {
		if (live) {
			live.textContent = '';
			window.setTimeout(function () { live.textContent = text; }, 50);
		}
	}

	// True when a table row holds anything typed, chosen or attached, or an error.
	function rowFilled(row) {
		if (row.querySelector('.sqf-has-error')) { return true; }
		return Array.prototype.some.call(row.querySelectorAll('input, select'), function (el) {
			if (el.type === 'checkbox') { return el.checked; }
			if (el.type === 'file') { return !!(el.files && el.files.length); }
			return el.value !== '';
		});
	}

	// --- Position-dependent sections and required markers ------------------
	var job = document.getElementById('sqf-job');
	// Required: a red asterisk (screen readers hear "required"); optional: no mark.
	// Matches SQF_Form::req_inner() in PHP.
	function setMarker(marker, required) {
		marker.textContent = '';
		if (!required) { return; }
		var star = document.createElement('span');
		star.className = 'sqf-star';
		star.setAttribute('aria-hidden', 'true');
		star.textContent = '*';
		var sr = document.createElement('span');
		sr.className = 'sqf-sr';
		sr.textContent = 'required';
		marker.appendChild(star);
		marker.appendChild(sr);
	}

	function applyJob(isChange) {
		var option = job.options[job.selectedIndex];
		var hasJob = option && option.value !== '';
		var category = hasJob ? option.getAttribute('data-category') : '';
		var bedCtet = hasJob ? option.getAttribute('data-bed-ctet') : 'optional';
		var pg = hasJob && option.getAttribute('data-pg') === '1';
		var hideTeaching = bedCtet === 'hidden';

		form.querySelectorAll('.sqf-teaching').forEach(function (block) {
			block.hidden = hideTeaching;
			// Disabled controls are not submitted, so hidden files are never uploaded.
			block.querySelectorAll('input, textarea, select').forEach(function (el) {
				el.disabled = hideTeaching;
			});
		});

		// The post graduation row shows only for posts that ask for it (or when
		// it already holds something); others add PG with "+ Add qualification".
		form.querySelectorAll('.sqf-pg-only').forEach(function (row) {
			var show = pg || rowFilled(row);
			row.hidden = !show;
			row.querySelectorAll('input, select').forEach(function (el) { el.disabled = !show; });
		});

		if (hasJob) {
			form.querySelectorAll('.sqf-req[data-req]').forEach(function (marker) {
				var rule = marker.getAttribute('data-req');
				var required = null;
				if (rule === 'academic') { required = category === 'academic'; }
				if (rule === 'pg') { required = pg; }
				if (rule === 'teaching') { required = bedCtet === 'required'; }
				if (required !== null) {
					setMarker(marker, required);
				}
			});
		}
		// Age limit hint for posts with their own range.
		var ageHint = form.querySelector('[data-sqf-age-hint]');
		if (ageHint) {
			var age = hasJob ? (option.getAttribute('data-age') || '').split('-') : [];
			ageHint.textContent = age.length === 2
				? 'Age limit for this post: ' + age[0] + ' to ' + age[1] + ' years.'
				: '';
		}
		if (isChange) {
			announce(hideTeaching ? 'B.Ed. and CTET rows hidden for this position.' : 'B.Ed. and CTET rows shown for this position.');
		}
	}
	if (job) {
		job.addEventListener('change', function () { applyJob(true); });
		applyJob(false);
	}

	// --- One team's posts (inside the careers page, 2026-12-16) --------------
	// The page sends {sqf:'team', team:'mobile'} when "Apply for this team" is
	// clicked. Only that team's posts stay in the list, with a button to show
	// them all again. Options are taken out rather than hidden, because phones
	// ignore hidden options. The server still accepts any open post.
	var teamNote = form.querySelector('[data-sqf-team-note]');
	if (job && teamNote && job.getAttribute('data-teams') && window.parent !== window) {
		var teamNames = {};
		try { teamNames = JSON.parse(job.getAttribute('data-teams')) || {}; } catch (err) { teamNames = {}; }
		var parents = (job.getAttribute('data-parents') || '').split(' ');
		var allOptions = job.cloneNode(true);

		var showTeam = function (team) {
			var chosen = job.value;
			var only = team && teamNames.hasOwnProperty(team) && allOptions.querySelector('option[data-team="' + team + '"]') ? team : '';
			job.innerHTML = '';
			Array.prototype.forEach.call(allOptions.children, function (node) {
				if (node.tagName === 'OPTION') { job.appendChild(node.cloneNode(true)); return; }
				var group = node.cloneNode(false);
				Array.prototype.forEach.call(node.children, function (opt) {
					if (!only || opt.getAttribute('data-team') === only) { group.appendChild(opt.cloneNode(true)); }
				});
				if (group.children.length) { job.appendChild(group); }
			});
			var kept = job.querySelectorAll('option[value]:not([value=""])');
			job.value = '';
			if (chosen && job.querySelector('option[value="' + chosen + '"]')) { job.value = chosen; }
			else if (only && kept.length === 1) { job.value = kept[0].value; }
			teamNote.textContent = '';
			teamNote.hidden = !only;
			if (only) {
				teamNote.appendChild(document.createTextNode('Showing posts for ' + teamNames[only] + ' (' + kept.length + '). '));
				var all = document.createElement('button');
				all.type = 'button';
				all.className = 'sqf-link';
				all.textContent = 'Show all posts';
				all.addEventListener('click', function () { showTeam(''); job.focus(); });
				teamNote.appendChild(all);
			}
			applyJob(job.value !== chosen);
		};

		window.addEventListener('message', function (e) {
			if (e.source !== window.parent || parents.indexOf(e.origin) === -1 || !e.data || e.data.sqf !== 'team') { return; }
			showTeam(typeof e.data.team === 'string' ? e.data.team : '');
		});
		// Tell the page the form is ready, so a click made while it was still
		// loading is not lost.
		parents.forEach(function (origin) {
			if (origin) { window.parent.postMessage({ sqf: 'ready' }, origin); }
		});
	}

	// --- Experience totals ---------------------------------------------------
	function parseMonth(value) {
		var m = /^(\d{4})-(\d{2})$/.exec(value || '') || null;
		if (m) { return { y: +m[1], m: +m[2] }; }
		m = /^(\d{1,2})[\/-](\d{4})$/.exec(value || '');
		return m ? { y: +m[2], m: +m[1] } : null;
	}
	function formatMonths(n) {
		var y = Math.floor(n / 12), r = n % 12, parts = [];
		if (y) { parts.push(y + (y === 1 ? ' year' : ' years')); }
		if (r || !y) { parts.push(r + (r === 1 ? ' month' : ' months')); }
		return parts.join(' ');
	}
	function updateTotals() {
		var now = new Date();
		var thisMonth = { y: now.getFullYear(), m: now.getMonth() + 1 };
		var sum = 0;
		form.querySelectorAll('[data-sqf-exp]').forEach(function (row) {
			var from = parseMonth(row.querySelector('[name$="[from]"]').value);
			var current = row.querySelector('[name$="[current]"]');
			var toInput = row.querySelector('[name$="[to]"]');
			toInput.disabled = current.checked;
			var to = current.checked ? thisMonth : parseMonth(toInput.value);
			if (from && to) {
				var months = (to.y - from.y) * 12 + (to.m - from.m) + 1;
				if (months > 0) { sum += months; }
			}
		});
		var total = form.querySelector('[data-sqf-total]');
		if (total) {
			total.textContent = sum ? 'Total experience: ' + formatMonths(sum) : '';
		}
	}
	form.addEventListener('input', function (e) {
		if (e.target.closest('[data-sqf-exp]')) { updateTotals(); }
	});
	form.addEventListener('change', function (e) {
		if (e.target.closest('[data-sqf-exp]')) { updateTotals(); }
		if (e.target.id === 'sqf-fresher') { applyFresher(true); }
		if (e.target.id === 'sqf-fresher' || /\[current\]$/.test(e.target.name || '')) { applyEmployed(); }
	});
	updateTotals();

	// --- Freshers: hide the experience rows ----------------------------------
	// Hidden rows are disabled so they are not sent; unticking brings them
	// back with whatever was typed.
	var experience = form.querySelector('.sqf-experience');
	function applyFresher(isChange) {
		var fresher = document.getElementById('sqf-fresher');
		if (!fresher || !experience) { return; }
		experience.hidden = fresher.checked;
		experience.querySelectorAll('input, textarea, select').forEach(function (el) {
			el.disabled = fresher.checked;
		});
		if (!fresher.checked) { updateTotals(); } // Re-disables "To" for current jobs.
		if (isChange) {
			announce(fresher.checked ? 'Work experience section hidden.' : 'Work experience section shown.');
		}
	}
	applyFresher(false);

	// --- Current CTC and notice period: required only while working ---------
	function applyEmployed() {
		var fresher = document.getElementById('sqf-fresher');
		var employed = !(fresher && fresher.checked) &&
			form.querySelector('[data-sqf-exp] [name$="[current]"]:checked') !== null;
		form.querySelectorAll('.sqf-req[data-req="employed"]').forEach(function (marker) {
			setMarker(marker, employed);
		});
	}
	applyEmployed();

	// --- File pre-checks (the server checks again) -------------------------
	// In a table the "Attach" button shows the chosen file's name.
	function showAttached(input) {
		var box = input.closest('.sqf-attach');
		var text = box && box.querySelector('[data-sqf-attach-text]');
		if (!text) { return; }
		var file = input.files && input.files[0];
		text.textContent = file ? file.name : 'Attach';
		box.classList.toggle('sqf-attached', !!file);
	}
	form.querySelectorAll('input[type="file"][data-max-bytes]').forEach(function (input) {
		input.addEventListener('change', function () {
			var holder = input.closest('td') || input.parentNode;
			var msg = holder.querySelector('[data-sqf-file-msg]');
			var max = +input.getAttribute('data-max-bytes');
			var file = input.files && input.files[0];
			if (msg) { msg.textContent = ''; }
			if (file && file.size > max) {
				input.value = '';
				if (msg) { msg.textContent = 'This file is larger than 5 MB. Choose a smaller file.'; }
			}
			showAttached(input);
		});
	});

	// --- "+ Add" rows under the education and experience tables -------------
	// Every row is in the page already (so the form works without this script);
	// the empty extra ones are hidden until "+ Add" is pressed. Removing a row
	// moves the rows below it up, so "job 3" on screen is always job 3 in any
	// error message from the server.
	function clearRow(row) {
		row.querySelectorAll('input, select').forEach(function (el) {
			if (el.type === 'checkbox') { el.checked = false; } else { el.value = ''; }
			if (el.type === 'file') { showAttached(el); }
		});
		row.querySelectorAll('[data-sqf-file-msg]').forEach(function (m) { m.textContent = ''; });
	}
	function copyRow(from, to) {
		var src = from.querySelectorAll('input, select');
		var dst = to.querySelectorAll('input, select');
		for (var i = 0; i < src.length && i < dst.length; i++) {
			if (src[i].type === 'checkbox') {
				dst[i].checked = src[i].checked;
			} else if (src[i].type === 'file') {
				try { dst[i].files = src[i].files; } catch (err) { dst[i].value = ''; }
				showAttached(dst[i]);
			} else {
				dst[i].value = src[i].value;
			}
		}
	}
	form.querySelectorAll('[data-sqf-add-wrap]').forEach(function (wrap) {
		var table = wrap.previousElementSibling && wrap.previousElementSibling.querySelector('table');
		if (!table) { return; }
		var extras = Array.prototype.slice.call(table.querySelectorAll('[data-sqf-extra]'));
		var add = wrap.querySelector('[data-sqf-add]');
		var count = wrap.querySelector('[data-sqf-add-count]');
		function shown() { return extras.filter(function (r) { return !r.hidden; }).length; }
		function refresh() {
			var left = extras.length - shown();
			add.disabled = left === 0;
			count.textContent = left ? count.getAttribute('data-text').replace('%d', left) : 'You have added the most rows allowed.';
		}
		// Show every extra row up to the last one that holds something.
		var last = -1;
		extras.forEach(function (row, i) { if (rowFilled(row)) { last = i; } });
		extras.forEach(function (row, i) {
			row.hidden = i > last;
			var remove = row.querySelector('[data-sqf-remove]');
			if (!remove) { return; }
			remove.hidden = false;
			remove.addEventListener('click', function () {
				var end = shown() - 1;
				for (var j = i; j < end; j++) { copyRow(extras[j + 1], extras[j]); }
				clearRow(extras[end]);
				extras[end].hidden = true;
				refresh();
				updateTotals();
				applyEmployed();
				add.focus();
				announce('Row removed.');
			});
		});
		add.addEventListener('click', function () {
			var next = extras[shown()];
			if (!next) { return; }
			next.hidden = false;
			refresh();
			var first = next.querySelector('select, input');
			if (first) { first.focus(); }
			announce('Row added.');
		});
		wrap.hidden = false;
		refresh();
	});

	// --- Signature pad -------------------------------------------------------
	var drawBox = form.querySelector('[data-sqf-sig-draw]');
	var uploadBox = form.querySelector('[data-sqf-sig-upload]');
	var canvas = form.querySelector('[data-sqf-sig-canvas]');
	var dataField = form.querySelector('[data-sqf-sig-data]');
	var toDraw = form.querySelector('[data-sqf-sig-to-draw]');
	var uploadInput = document.getElementById('sqf-sig_file');

	if (drawBox && canvas && canvas.getContext && dataField) {
		var ctx = canvas.getContext('2d');
		var drawing = false;
		var hasInk = false;

		function reset() {
			// Match the canvas pixels to its shown shape (3:1, or 2:1 on phones)
			// so strokes are not stretched. Changing the size clears the canvas.
			if (canvas.clientWidth > 0) {
				var h = Math.round(canvas.width * canvas.clientHeight / canvas.clientWidth);
				if (h > 0 && h !== canvas.height) { canvas.height = h; }
			}
			ctx.fillStyle = '#ffffff';
			ctx.fillRect(0, 0, canvas.width, canvas.height);
			ctx.strokeStyle = '#000000';
			ctx.lineWidth = 3;
			ctx.lineCap = 'round';
			ctx.lineJoin = 'round';
			hasInk = false;
			dataField.value = '';
		}
		function point(e) {
			var rect = canvas.getBoundingClientRect();
			return {
				x: (e.clientX - rect.left) * (canvas.width / rect.width),
				y: (e.clientY - rect.top) * (canvas.height / rect.height)
			};
		}
		function showDraw() {
			drawBox.hidden = false;
			uploadBox.querySelector('label').hidden = true;
			uploadBox.querySelector('.sqf-hint').hidden = true;
			uploadInput.hidden = true;
			uploadInput.value = '';
			toDraw.hidden = true;
		}
		function showUpload() {
			drawBox.hidden = true;
			reset();
			uploadBox.querySelector('label').hidden = false;
			uploadBox.querySelector('.sqf-hint').hidden = false;
			uploadInput.hidden = false;
			toDraw.hidden = false;
			uploadInput.focus();
		}

		canvas.addEventListener('pointerdown', function (e) {
			drawing = true;
			canvas.setPointerCapture(e.pointerId);
			var p = point(e);
			ctx.beginPath();
			ctx.moveTo(p.x, p.y);
			ctx.lineTo(p.x + 0.1, p.y + 0.1);
			ctx.stroke();
			e.preventDefault();
		});
		canvas.addEventListener('pointermove', function (e) {
			if (!drawing) { return; }
			var p = point(e);
			ctx.lineTo(p.x, p.y);
			ctx.stroke();
			hasInk = true;
		});
		function finish() {
			if (!drawing) { return; }
			drawing = false;
			if (hasInk) {
				dataField.value = canvas.toDataURL('image/png');
			}
		}
		canvas.addEventListener('pointerup', finish);
		canvas.addEventListener('pointercancel', finish);

		form.querySelector('[data-sqf-sig-clear]').addEventListener('click', function () {
			reset();
			announce('Signature cleared.');
		});
		form.querySelector('[data-sqf-sig-to-upload]').addEventListener('click', showUpload);
		toDraw.addEventListener('click', function () {
			showDraw();
			canvas.focus();
		});

		showDraw();
		reset();
		window.addEventListener('resize', function () {
			if (!hasInk && !drawBox.hidden) { reset(); }
		});
	}

	// --- Prevent accidental double submission -------------------------------
	form.addEventListener('submit', function () {
		var button = form.querySelector('.sqf-submit');
		window.setTimeout(function () {
			button.disabled = true;
			button.textContent = 'Submitting…';
		}, 0);
	});
}());
