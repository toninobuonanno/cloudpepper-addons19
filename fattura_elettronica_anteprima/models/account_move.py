# -*- coding: utf-8 -*-
import base64
import binascii
import re

from lxml import etree

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.tools import file_open

# Nome standard SdI, es. IT01234567890_00001.xml o .xml.p7m
NOME_FATTURAPA = re.compile(
    r'^[A-Z]{2}[A-Z0-9]{2,28}_[A-Z0-9]{1,5}\.xml(\.p7m)?$', re.IGNORECASE)

SPAZIO_NOMI = {
    'FatturaElettronica':
        'http://ivaservizi.agenziaentrate.gov.it/docs/xsd/fatture/v1.2',
    'FatturaElettronicaSemplificata':
        'http://ivaservizi.agenziaentrate.gov.it/docs/xsd/fatture/v1.0',
}

FOGLI_STILE = {
    'assosoftware': 'foglio_stile_assosoftware.xsl',
    'ufficiale': 'foglio_stile_fatturapa_ufficiale.xsl',
}


class AccountMove(models.Model):
    _inherit = 'account.move'

    # Calcolato al momento e non salvato: vale quindi anche per le fatture
    # gia' presenti e per qualsiasi canale di caricamento.
    fattura_xml_attachment_id = fields.Many2one(
        'ir.attachment', string='File Fattura Elettronica',
        compute='_compute_fattura_xml_attachment_id',
    )

    @api.depends('attachment_ids', 'l10n_it_edi_attachment_file')
    def _compute_fattura_xml_attachment_id(self):
        for move in self:
            move.fattura_xml_attachment_id = move._get_fattura_xml_attachment()

    def _get_fattura_xml_attachment(self):
        self.ensure_one()
        Attachment = self.env['ir.attachment']
        if not self._origin.id or not self.is_invoice(include_receipts=True):
            return Attachment
        # Il file inviato allo SdI e' salvato con res_field valorizzato, che
        # la ricerca esclude se non viene richiesto esplicitamente.
        candidati = Attachment.sudo().search([
            ('res_model', '=', 'account.move'),
            ('res_id', '=', self._origin.id),
            ('res_field', 'in', (False, 'l10n_it_edi_attachment_file')),
            '|', ('name', '=ilike', '%.xml'), ('name', '=ilike', '%.p7m'),
        ], order='id desc')
        standard = candidati.filtered(
            lambda a: NOME_FATTURAPA.match(a.name or ''))
        # Prima i nomi standard, poi gli altri (es. "fattura (1).xml"):
        # in ogni caso conta il contenuto.
        for allegato in standard + (candidati - standard):
            if self._leggi_fattura_xml(allegato) is not None:
                return allegato.sudo(False)
        return Attachment

    @api.model
    def _leggi_fattura_xml(self, allegato):
        """Albero XML della fattura (firma .p7m rimossa) oppure None."""
        # Il client web apre le schede con bin_size=True: senza azzerarlo
        # 'raw' restituirebbe la dimensione del file, non il contenuto.
        contenuto = allegato.with_context(bin_size=False).raw or b''
        varianti = [contenuto]
        if (allegato.name or '').lower().endswith('.p7m'):
            # Alcuni programmi salvano il .p7m come testo base64
            try:
                varianti.append(base64.b64decode(
                    b''.join(contenuto.split()), validate=True))
            except (binascii.Error, ValueError):
                pass
        for dati in varianti:
            if not dati:
                continue
            albero = self._parse_xml_with_recovery(dati, allegato.name)
            if (albero is not None and etree.QName(albero).localname
                    .startswith('FatturaElettronica')):
                return albero
        return None

    @api.model
    def _normalizza_spazio_nomi(self, albero):
        """I fogli di stile riconoscono solo lo spazio dei nomi ufficiale
        sulla radice: senza questo passaggio certi file danno una pagina
        vuota."""
        for nodo in albero.iter(etree.Element):
            nodo.tag = etree.QName(nodo).localname
        if albero.tag in SPAZIO_NOMI:
            albero.tag = '{%s}%s' % (SPAZIO_NOMI[albero.tag], albero.tag)
        return albero

    def _render_fattura_xml(self, stile):
        """HTML dell'anteprima con il foglio di stile richiesto."""
        self.ensure_one()
        allegato = self._get_fattura_xml_attachment()
        if not allegato:
            raise UserError(_(
                'Nessuna fattura elettronica (.xml o .p7m) leggibile tra gli '
                'allegati di questo documento.'))
        albero = self._normalizza_spazio_nomi(
            self._leggi_fattura_xml(allegato.sudo()))
        percorso = 'fattura_elettronica_anteprima/data/%s' % FOGLI_STILE[stile]
        with file_open(percorso, 'rb') as xsl:
            trasforma = etree.XSLT(
                etree.parse(xsl),
                access_control=etree.XSLTAccessControl.DENY_ALL)
        risultato = trasforma(albero)
        corpo = risultato.xpath('string(//body)') if risultato.getroot() \
            is not None else ''
        if not corpo.strip():
            raise UserError(_(
                'Questo foglio di stile non supporta il formato del file %s. '
                "Provare con l'altra anteprima.", allegato.sudo().name))
        return str(risultato)

    def _action_anteprima_fattura(self, stile):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_url',
            'url': '/fattura_elettronica/anteprima/%s/%d' % (stile, self.id),
            'target': 'new',
        }

    def action_anteprima_assosoftware(self):
        return self._action_anteprima_fattura('assosoftware')

    def action_anteprima_ufficiale(self):
        return self._action_anteprima_fattura('ufficiale')
