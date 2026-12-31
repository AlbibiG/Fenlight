# -*- coding: utf-8 -*-
"""
Trailers play in SlyGuy Trailers. It is installed from SlyGuy's own repository the first time a trailer is played,
so Kodi keeps it updated when YouTube changes something.
"""
import os
import requests
from io import BytesIO
from zipfile import ZipFile
from modules import kodi_utils

addon_id, repository_id = 'slyguy.trailers', 'repository.slyguy'
repository_url = 'https://slyguy.uk/repository.slyguy.zip'

def trailer_url(video_id):
	# the YouTube add-on is only used by those who already have it, and not SlyGuy Trailers
	if not kodi_utils.addon_enabled(addon_id) and kodi_utils.addon_enabled('plugin.video.youtube'): return 'plugin://plugin.video.youtube/play/?video_id=%s' % video_id
	return 'plugin://%s/play/?video_id=%s' % (addon_id, video_id)

def current_trailer(meta):
	"""Info that was saved before can have a link for the other add-on"""
	if meta and meta.get('trailer') and 'video_id=' in meta['trailer']: meta['trailer'] = trailer_url(meta['trailer'].split('video_id=')[1])
	return meta

def ready():
	"""Offers to install or enable SlyGuy Trailers when needed. False if it can't be used"""
	if kodi_utils.addon_enabled(addon_id): return True
	if kodi_utils.addon_installed(addon_id):
		if not kodi_utils.confirm_dialog(heading='Trailers', text='SlyGuy Trailers is needed to play trailers, and it is disabled.[CR]Enable it now?', ok_label='Yes', cancel_label='No'): return False
		_enable(addon_id)
	else:
		if not kodi_utils.confirm_dialog(heading='Trailers', text='Trailers play in the [B]SlyGuy Trailers[/B] add-on.[CR]Install it now, together with the SlyGuy Repository (slyguy.uk) that keeps it updated?',
			ok_label='Yes', cancel_label='No'): return False
		kodi_utils.show_busy_dialog()
		try: available = _add_repository() and _wait_for_listing()
		except Exception as e:
			kodi_utils.logger('trailers install', severity='medium', notify=False, error_message=str(e))
			available = False
		finally: kodi_utils.hide_busy_dialog()
		if not available:
			kodi_utils.ok_dialog(heading='Trailers', text='The SlyGuy Repository could not be reached.[CR]Please try again later.')
			return False
		# Kodi asks to confirm, and this returns once it is installed or declined
		kodi_utils.execute_builtin('InstallAddon(%s)' % addon_id, True)
	if kodi_utils.addon_enabled(addon_id): return True
	kodi_utils.notification('SlyGuy Trailers was not installed', 4000)
	return False

def _enable(name):
	kodi_utils.get_jsonrpc({'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.SetAddonEnabled', 'params': {'addonid': name, 'enabled': True}})
	kodi_utils.sleep(500)

def _add_repository():
	if not kodi_utils.addon_installed(repository_id):
		response = requests.get(repository_url, timeout=20)
		response.raise_for_status()
		with ZipFile(BytesIO(response.content)) as zipfile:
			names = zipfile.namelist()
			if '%s/addon.xml' % repository_id not in names or any(not i.startswith('%s/' % repository_id) or '..' in i for i in names): raise ValueError('unexpected files in the repository zip')
			zipfile.extractall(kodi_utils.translate_path('special://home/addons/'))
		kodi_utils.update_local_addons()
	if not kodi_utils.addon_enabled(repository_id): _enable(repository_id)
	return kodi_utils.addon_enabled(repository_id)

def _wait_for_listing():
	"""Kodi has to read the repository before it can install from it"""
	kodi_utils.execute_builtin('UpdateAddonRepos')
	monitor = kodi_utils.kodi_monitor()
	for _ in range(60):
		result = kodi_utils.get_jsonrpc({'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.GetAddons', 'params': {'installed': False}}) or {}
		if any(i['addonid'] == addon_id for i in result.get('addons') or []): return True
		if monitor.abortRequested(): return False
		kodi_utils.sleep(1000)
	return False
