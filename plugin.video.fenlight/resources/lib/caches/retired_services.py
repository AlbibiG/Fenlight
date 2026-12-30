# -*- coding: utf-8 -*-
"""
Trakt and Real-Debrid are no longer supported. This carries over what they left behind on a device: the watch history kept
by Trakt, settings that pointed at either service, and saved menu items or widgets that open one of their lists.
"""
import sqlite3 as database
from ast import literal_eval
from datetime import datetime
from os import path
from modules import kodi_utils

retired_context_items, retired_extras = ('in_trakt_list', 'trakt_manager'), ('2054', '2058')

def is_retired(params):
	"""True if these url params open something that belonged to Trakt or Real-Debrid. Names are never looked at"""
	if not isinstance(params, dict): return False
	mode, action = str(params.get('mode') or ''), str(params.get('action') or '')
	if 'trakt' in mode or 'real_debrid' in mode or 'build_my_calendar' in mode or action.startswith('trakt_'): return True
	return mode == 'navigator.certifications' and params.get('menu_type') in ('tvshow', 'anime')

def without_retired(contents):
	return [i for i in contents if not is_retired(i)] if isinstance(contents, list) else contents

def retire_settings(current):
	"""Runs at each start, before obsolete settings are removed. Does nothing once the stored values are converted"""
	from caches.settings_cache import set_setting
	if current.get('nextep.include_unwatched') in ('1', '3'):
		set_setting('nextep.include_unwatched', {'1': '0', '3': '2'}[current['nextep.include_unwatched']])
	for setting_id, retired, empty in (('context_menu.order', retired_context_items, None), ('extras.enabled', retired_extras, 'noop')):
		values = (current.get(setting_id) or '').split(',')
		kept = [i for i in values if not i.strip() in retired]
		if len(kept) != len(values): set_setting(setting_id, ','.join(kept) or empty)
	if current.get('watched_indicators') == '1':
		# only leave Trakt once its history is safely copied, otherwise try again at the next start
		copied = copy_trakt_history()
		set_setting('watched_indicators', '0')
		kodi_utils.logger('retire_settings', 'Trakt history moved to Fen Light: %d watched, %d in progress, %d hidden shows' % copied)

def copy_trakt_history():
	"""Merge the last synced copy of the Trakt history into the history Fen Light keeps itself. All or nothing"""
	from caches.base_cache import database_locations
	from modules.settings import utc_offset
	from modules.utils import format_timestamp
	watched_path = database_locations('watched_db')
	trakt_path = path.join(path.dirname(watched_path), 'traktcache.db')
	if not path.exists(trakt_path): return 0, 0, 0
	offset = utc_offset()
	def _local_time(value):
		try: return format_timestamp(datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp(), offset)
		except: return value or ''
	def _key(row):
		# movies are stored without a season and episode
		if row[0] == 'movie': return 'movie', str(row[1]), None, None
		return row[0], str(row[1]), int(row[2]), int(row[3])
	source = database.connect(trakt_path, timeout=20)
	try:
		watched = source.execute('SELECT db_type, media_id, season, episode, last_played, title FROM watched').fetchall()
		progress = source.execute('SELECT db_type, media_id, season, episode, resume_point, curr_time, last_played, title FROM progress').fetchall()
		hidden = source.execute('SELECT data FROM trakt_data WHERE id = ?', ('trakt_hidden_items_dropped',)).fetchone()
	finally: source.close()
	hidden = [int(i) for i in literal_eval(hidden[0]) or [] if i] if hidden else []
	target = database.connect(watched_path, timeout=20)
	try:
		with target:
			existing = {_key(i): i[4] or '' for i in target.execute('SELECT db_type, media_id, season, episode, last_played FROM watched').fetchall()}
			for row in watched:
				key, last_played = _key(row), _local_time(row[4])
				if key in existing and existing[key] >= last_played: continue
				target.execute('DELETE FROM watched WHERE db_type = ? AND media_id = ? AND season IS ? AND episode IS ?', key)
				target.execute('INSERT INTO watched VALUES (?, ?, ?, ?, ?, ?)', key + (last_played, row[5]))
				existing[key] = last_played
			for row in progress:
				key = _key(row)
				target.execute('DELETE FROM progress WHERE db_type = ? AND media_id = ? AND season IS ? AND episode IS ?', key)
				target.execute('INSERT INTO progress VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)', key + (row[4], row[5], _local_time(row[6]), 0, row[7]))
			if hidden:
				stored = target.execute('SELECT status FROM watched_status WHERE db_type = ?', ('hidden_progress_items',)).fetchone()
				stored = (literal_eval(stored[0]) or []) if stored else []
				target.execute('INSERT OR REPLACE INTO watched_status VALUES (?, ?, ?)', ('hidden_progress_items', 'hidden', repr(list(dict.fromkeys(stored + hidden)))))
	finally: target.close()
	return len(watched), len(progress), len(hidden)
