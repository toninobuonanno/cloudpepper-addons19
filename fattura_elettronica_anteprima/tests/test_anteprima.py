# -*- coding: utf-8 -*-
import base64

from odoo.tests import HttpCase, tagged
from odoo.tools import file_open

CARTELLA = 'l10n_it_edi/tests/import_xmls/'


@tagged('post_install', '-at_install')
class TestAnteprimaFattura(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.xml = file_open(CARTELLA + 'IT01234567890_FPR01.xml', 'rb').read()
        cls.p7m = file_open(CARTELLA + 'IT01234567890_FPR01.xml.p7m', 'rb').read()

    def _fattura(self, nome, contenuto):
        move = self.env['account.move'].create({'move_type': 'in_invoice'})
        if nome:
            self.env['ir.attachment'].create({
                'name': nome, 'raw': contenuto,
                'res_model': 'account.move', 'res_id': move.id,
            })
        move.invalidate_recordset()
        return move

    def _verifica(self, move):
        self.assertTrue(move.fattura_xml_attachment_id)
        for stile in ('assosoftware', 'ufficiale'):
            html = move._render_fattura_xml(stile)
            self.assertIn('SOCIETA', html.upper())

    def test_xml(self):
        self._verifica(self._fattura('IT01234567890_FPR01.xml', self.xml))

    def test_p7m(self):
        self._verifica(self._fattura('IT01234567890_FPR01.xml.p7m', self.p7m))

    def test_p7m_base64(self):
        self._verifica(self._fattura(
            'IT01234567890_FPR01.xml.p7m', base64.encodebytes(self.p7m)))

    def test_nome_non_standard(self):
        self._verifica(self._fattura('fattura (1).xml', self.xml))

    def test_senza_fattura(self):
        self.assertFalse(self._fattura(None, None).fattura_xml_attachment_id)
        self.assertFalse(self._fattura(
            'altro.xml', b'<?xml version="1.0"?><ordine/>'
        ).fattura_xml_attachment_id)

    def test_apertura_dal_browser(self):
        # Il client web apre la scheda con bin_size=True: i campi binari
        # contengono la dimensione, non il contenuto.
        for nome, dati in (('IT01234567890_FPR01.xml', self.xml),
                           ('IT01234567890_FPR01.xml.p7m', self.p7m)):
            move = self._fattura(nome, dati)
            letto = move.with_context(bin_size=True).web_read(
                {'fattura_xml_attachment_id': {'fields': {'display_name': {}}}})
            self.assertEqual(
                letto[0]['fattura_xml_attachment_id']['display_name'], nome)

    def test_controller(self):
        move = self._fattura('IT01234567890_FPR01.xml.p7m', self.p7m)
        url = '/fattura_elettronica/anteprima/%s/%d'
        self.authenticate('admin', 'admin')
        for stile in ('assosoftware', 'ufficiale'):
            risposta = self.url_open(url % (stile, move.id))
            self.assertEqual(risposta.status_code, 200)
        self.assertEqual(
            self.url_open(url % ('inesistente', move.id)).status_code, 404)
