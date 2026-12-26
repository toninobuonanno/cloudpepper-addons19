# -*- coding: utf-8 -*-
import logging

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request

from ..models.account_move import FOGLI_STILE

_logger = logging.getLogger(__name__)


class AnteprimaFatturaElettronica(http.Controller):

    @http.route('/fattura_elettronica/anteprima/<string:stile>/<int:move_id>',
                type='http', auth='user', readonly=True)
    def anteprima(self, stile, move_id, **kwargs):
        move = request.env['account.move'].browse(move_id).exists()
        if stile not in FOGLI_STILE or not move:
            raise request.not_found()
        move.check_access('read')
        html = move._render_fattura_xml(stile)
        nome = (move.fattura_xml_attachment_id.sudo().name or 'fattura')
        nome = nome.rsplit('.p7m', 1)[0].rsplit('.xml', 1)[0]
        try:
            pdf = request.env['ir.actions.report']._run_wkhtmltopdf([html])
        except (UserError, OSError):
            _logger.exception('Anteprima PDF non riuscita per %s, mostro HTML',
                              move_id)
            return request.make_response(html, headers=[
                ('Content-Type', 'text/html; charset=utf-8'),
                ('Content-Security-Policy',
                 "sandbox; default-src 'none'; style-src 'unsafe-inline'; "
                 "img-src data:"),
            ])
        return request.make_response(pdf, headers=[
            ('Content-Type', 'application/pdf'),
            ('Content-Length', len(pdf)),
            ('Content-Disposition',
             http.content_disposition(nome + '.pdf', 'inline')),
        ])
