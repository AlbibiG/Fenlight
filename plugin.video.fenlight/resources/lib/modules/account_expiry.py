# -*- coding: utf-8 -*-
"""
Warns before a debrid or Easynews account runs out. A service that can't be reached or gives no date is never reported as expired.
"""
import re
import json
from datetime import datetime
from caches.settings_cache import get_setting, set_setting
from modules import kodi_utils, settings

def _premiumize():
	from apis.premiumize_api import PremiumizeAPI
	return PremiumizeAPI().account_info()['premium_until']

def _alldebrid():
	from apis.alldebrid_api import AllDebridAPI
	return AllDebridAPI().account_info()['user']['premiumUntil']

def _offcloud():
	from apis.offcloud_api import OffcloudAPI
	info = OffcloudAPI().account_info()
	return info.get('expirationDate') or info.get('expiration_date')

def _easydebrid():
	from apis.easydebrid_api import EasyDebridAPI
	return EasyDebridAPI().account_info()['paid_until']

def _torbox():
	from apis.torbox_api import TorBoxAPI
	return TorBoxAPI().account_info()['data']['premium_expires_at']

def _easynews():
	from apis.easynews_api import EasyNewsAPI
	return EasyNewsAPI().account_info()[2]

services = (('pm', 'Premiumize', _premiumize), ('ad', 'AllDebrid', _alldebrid), ('oc', 'Offcloud', _offcloud), ('ed', 'EasyDebrid', _easydebrid),
			('tb', 'TorBox', _torbox), ('easynews', 'Easynews', _easynews))

def expiry_date(value):
	"""The local date of a timestamp or ISO date, or None if there isn't one"""
	try:
		if isinstance(value, bool) or not value: return None
		if isinstance(value, (int, float)) or re.match(r'^\d+(\.\d+)?$', str(value)):
			value = float(value)
			return datetime.fromtimestamp(value / 1000 if value > 100000000000 else value).date()
		match = re.match(r'^(\d{4}-\d\d-\d\d)(?:[T ](\d\d:\d\d:\d\d)(?:\.\d+)?\s*(Z|[+-]\d\d:?\d\d)?)?', str(value).strip())
		day, clock, zone = match.groups()
		if not clock or not zone: return datetime.fromisoformat(day).date()
		zone = '+00:00' if zone == 'Z' else zone if ':' in zone else '%s:%s' % (zone[:3], zone[3:])
		return datetime.fromisoformat('%sT%s%s' % (day, clock, zone)).astimezone().date()
	except: return None

def accounts():
	"""(id, name, expiry date or None, whether the service answered) of every enabled account"""
	results = []
	for service, name, function in services:
		if service == 'easynews': active = settings.easynews_authorized() and get_setting('fenlight.provider.easynews', 'false') == 'true'
		else: active = settings.enabled_debrids_check(service)
		if not active: continue
		try: results.append((service, name, expiry_date(function()), True))
		except Exception as e:
			kodi_utils.logger('account_expiry %s' % name, severity='low', notify=False, error_message=type(e).__name__)
			results.append((service, name, None, False))
	return results

def time_left(days):
	if days < 0: return 'has expired'
	return {0: 'expires today', 1: 'expires tomorrow'}.get(days, 'expires in %d days' % days)

def warnings(found, today, warn_days, warned):
	"""Texts to show now, and what to remember. Each account is mentioned when it enters the warning period, then with 3 days
	and 1 day left, on the day itself and once after it"""
	texts, remember = [], dict(warned)
	for service, name, expires, _answered in found:
		if not expires: continue
		days = (expires - today).days
		if days > warn_days: remember.pop(service, None); continue
		stage = -1 if days < 0 else min(i for i in (0, 1, 3, warn_days) if i >= days)
		previous = warned.get(service)
		if previous and previous[0] == str(expires) and previous[1] <= stage: continue
		remember[service] = [str(expires), stage]
		# an account that ran out long ago is no news
		if days >= -30: texts.append('%s %s' % (name, time_left(days)))
	return texts, remember

def check():
	warn_days = settings.account_expiry_days()
	if not warn_days: return
	try: warned = json.loads(get_setting('fenlight.account_expiry_warned', '{}'))
	except: warned = {}
	if not isinstance(warned, dict): warned = {}
	texts, remember = warnings(accounts(), datetime.now().date(), warn_days, warned)
	if remember != warned: set_setting('account_expiry_warned', json.dumps(remember))
	for text in texts:
		kodi_utils.notification(text, 8000)
		kodi_utils.sleep(8500)

def show_accounts():
	kodi_utils.show_busy_dialog()
	try: found = accounts()
	finally: kodi_utils.hide_busy_dialog()
	if not found: return kodi_utils.ok_dialog(heading='Account Expiry', text='No accounts are enabled.')
	today, lines = datetime.now().date(), []
	for _service, name, expires, answered in found:
		if not answered: lines.append('[B]%s[/B]: could not be checked' % name)
		elif not expires: lines.append('[B]%s[/B]: no expiry date given' % name)
		else: lines.append('[B]%s[/B]: %s (%s)' % (name, time_left((expires - today).days), expires))
	kodi_utils.ok_dialog(heading='Account Expiry', text='[CR]'.join(lines))
