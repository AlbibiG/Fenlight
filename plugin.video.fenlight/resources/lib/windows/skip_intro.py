# -*- coding: utf-8 -*-
import time
from windows.base_window import BaseDialog

class SkipIntro(BaseDialog):
	"""A button over the video. Returns True if it was pressed. Goes away by itself so the remote controls the video again"""
	seconds_visible = 15

	def __init__(self, *args, **kwargs):
		BaseDialog.__init__(self, *args)
		self.end_time = kwargs.get('end_time')
		self.setProperty('skip_label', 'Skip %s' % kwargs.get('label', 'Intro'))
		self.selected, self.closed = False, False

	def onInit(self):
		self.setFocusId(10)
		self.monitor()

	def run(self):
		self.doModal()
		self.clearProperties()
		self.clear_modals()
		return self.selected

	def onAction(self, action):
		if action in self.closing_actions: self.closed = True

	def onClick(self, controlID):
		self.selected, self.closed = True, True

	def monitor(self):
		close_at = time.time() + self.seconds_visible
		try:
			while not self.closed and time.time() < close_at and self.player.isPlayingVideo() and self.player.getTime() < self.end_time - 1: self.sleep(100)
		except: pass
		self.close()
