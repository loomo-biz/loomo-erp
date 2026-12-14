"""Outgoing-email branding logic and content. Kept out of hooks.py on purpose
— hooks.py should stay a thin table of registrations (dotted-path references
and short literals), matching erpnext's own hooks.py convention, not carry a
30-line HTML template inline."""


DEFAULT_MAIL_FOOTER = """
	<div class="loomo-email-footer-wrapper" style="font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;">
		<table border="0" cellpadding="0" cellspacing="0" width="100%" style="width: 100%; border-collapse: collapse; margin-bottom: 16px;">
			<tr>
				<td align="left" valign="top" style="vertical-align: top; text-align: left;">
					<img src="/assets/loomo/images/logo.png" alt="LOOMO" height="24" style="height: 24px; width: auto; display: block; border: 0;" />
					<div style="margin-top: 6px; font-size: 13px; color: #6B7280; font-weight: 400; line-height: 1.4;">
						Clarity &middot; focus &middot; perspective
					</div>
				</td>
				<td align="right" valign="top" style="vertical-align: top; text-align: right;">
					<div style="font-size: 13px; font-weight: 500; white-space: nowrap;">
						<a href="{{ site_url or '#' }}" style="color: #6366F1; text-decoration: none; margin-left: 16px;">Website</a>
						<a href="{{ site_url or '#' }}/help" style="color: #6366F1; text-decoration: none; margin-left: 16px;">Help Center</a>
						<a href="{{ site_url or '#' }}/app/settings" style="color: #6366F1; text-decoration: none; margin-left: 16px;">Settings</a>
					</div>
				</td>
			</tr>
		</table>
		<div style="border-top: 1px solid #E5E7EB; margin: 16px 0 14px 0;"></div>
		<div style="font-size: 12px; color: #9CA3AF; line-height: 1.6; margin-bottom: 4px;">
			This is an automated message from your LOOMO workspace. Please do not reply to this email.
		</div>
		<div style="font-size: 12px; color: #9CA3AF; line-height: 1.6; margin-bottom: 8px;">
			LOOMO &middot; 123 Example Street, District 1, Ho Chi Minh City, Vietnam
		</div>
		<div style="font-size: 12px; color: #6B7280; line-height: 1.6;">
			<a href="{{ unsubscribe_url or '#' }}" style="color: #6B7280; text-decoration: underline;">Unsubscribe</a> &nbsp;&middot;&nbsp;
			<a href="{{ unsubscribe_url or '#' }}" style="color: #6B7280; text-decoration: underline;">Email preferences</a>
		</div>
	</div>
"""
