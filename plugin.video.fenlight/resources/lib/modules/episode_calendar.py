# -*- coding: utf-8 -*-
"""
Episodes of the shows someone follows that air around today, with dates from TMDb. Followed means watched before and not
hidden from progress, or in the Fen Light favorites.
"""
from modules import settings, watched_status as ws
from modules.metadata import tvshow_meta, episodes_meta
from modules.utils import TaskPool, get_datetime, adjust_premiered_date, title_key

def calendar_episodes():
	"""In the order they are shown"""
	current_date, adjust_hours = get_datetime(), settings.date_offset()
	previous_days, future_days = settings.calendar_days()
	api_key, mpaa_region = settings.tmdb_api_key(), settings.mpaa_region()
	found = []
	def _air_date(value):
		"""The local date if it is in the calendar, otherwise None"""
		try: air_date = adjust_premiered_date(value, adjust_hours)[0]
		except: return None
		return air_date if air_date and -previous_days <= (air_date - current_date).days <= future_days else None
	def _process(_position, tmdb_id):
		meta = tvshow_meta('tmdb_id', tmdb_id, api_key, mpaa_region, current_date)
		if not meta or meta.get('blank_entry'): return
		extra_info = meta.get('extra_info') or {}
		# only the seasons of the last and next episode can be airing now, so most shows need nothing more than their saved info
		nearby = [i for i in (extra_info.get('last_episode_to_air'), extra_info.get('next_episode_to_air')) if i and i.get('season_number') and _air_date(i.get('air_date'))]
		for season in {i['season_number'] for i in nearby}:
			for item in _season_episodes(season, meta, [i for i in nearby if i['season_number'] == season], current_date):
				air_date = _air_date(item['premiered'])
				if air_date: found.append({'media_ids': {'tmdb': meta['tmdb_id']}, 'season': item['season'], 'episode': item['episode'], 'air_date': air_date, 'title': meta['title']})
	shows = followed_shows()
	[i.join() for i in TaskPool().tasks_enumerate(_process, shows, min(len(shows), settings.max_threads()))]
	found.sort(key=lambda i: (title_key(i['title']).lower(), i['season'], i['episode']))
	found.sort(key=lambda i: i['air_date'], reverse=settings.calendar_latest_first())
	return found

def followed_shows():
	shows = [i['media_ids']['tmdb'] for i in ws.get_next_episodes(0)]
	hidden = ws.get_hidden_progress_items(settings.watched_indicators())
	shows = [i for i in shows if i not in hidden]
	if settings.calendar_include_favorites():
		from caches.favorites_cache import favorites_cache
		try: shows.extend(int(i['tmdb_id']) for i in favorites_cache.get_favorites('tvshow'))
		except: pass
	return list(dict.fromkeys(shows))

def _season_episodes(season, meta, nearby, current_date):
	"""Seasons are saved for a long time, so read one again when it doesn't agree with the show about its last or next episode"""
	from caches.meta_cache import meta_cache
	from modules.kodi_utils import get_property, set_property
	episodes = episodes_meta(season, meta) or []
	dates = {i['episode']: i['premiered'] for i in episodes}
	if all(dates.get(i['episode_number']) == i['air_date'] for i in nearby): return episodes
	# at most once a day, as TMDb itself can disagree
	season_id = '%s_%s' % (meta['tmdb_id'], season)
	checked = 'fenlight.calendar_checked_%s' % season_id
	if get_property(checked) == str(current_date): return episodes
	set_property(checked, str(current_date))
	meta_cache.delete_season(season_id)
	return episodes_meta(season, meta) or []
