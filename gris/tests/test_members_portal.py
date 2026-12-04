from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from gris.api import members_portal


class TestMembersPortal(TestCase):
	def test_update_member_allows_linked_responsavel_only_on_guarda(self):
		doc = SimpleNamespace(name="ASSOC-1", save=MagicMock(), set=MagicMock())
		meta = MagicMock()
		meta.get_field.side_effect = lambda fieldname: SimpleNamespace(
			fieldtype="Check" if fieldname == "pais_divorciados" else "Data"
		)

		with (
			patch.object(members_portal, "_can_manage_member", return_value=False),
			patch.object(members_portal, "_is_linked_responsavel", return_value=True),
			patch.object(members_portal.frappe, "get_doc", return_value=doc),
			patch.object(members_portal.frappe, "get_meta", return_value=meta),
			patch.object(
				members_portal.frappe,
				"parse_json",
				return_value={"pais_divorciados": 1, "telefone": "+5511999999999", "area": "X"},
			),
			patch.object(members_portal.frappe.db, "commit"),
			patch.object(
				members_portal.frappe, "session", SimpleNamespace(user="resp@example.com"), create=True
			),
		):
			result = members_portal.update_member(
				"ASSOC-1",
				'{"pais_divorciados": 1, "telefone": "+5511999999999", "area": "X"}',
			)

		self.assertTrue(result["success"])
		# Só a guarda: telefone e o resto do cadastro vêm do SIGUE.
		doc.set.assert_called_once_with("pais_divorciados", 1)
		doc.save.assert_called_once_with(ignore_permissions=True)

	def test_update_member_blocks_unlinked_responsavel(self):
		doc = SimpleNamespace(name="ASSOC-1", save=MagicMock(), set=MagicMock())

		with (
			patch.object(members_portal, "_can_manage_member", return_value=False),
			patch.object(members_portal, "_is_linked_responsavel", return_value=False),
			patch.object(members_portal.frappe, "get_doc", return_value=doc),
			patch.object(members_portal.frappe, "parse_json", return_value={"pais_divorciados": 1}),
			patch.object(
				members_portal.frappe, "session", SimpleNamespace(user="resp@example.com"), create=True
			),
		):
			result = members_portal.update_member("ASSOC-1", '{"pais_divorciados": 1}')

		self.assertTrue(result["success"])
		self.assertEqual(result["applied"], {})
		doc.save.assert_not_called()

	def test_update_member_gestor_only_on_afastamento_and_guarda(self):
		"""O cadastro vem do SIGUE: pelo portal a gestão só mexe em afastamento e guarda."""
		doc = SimpleNamespace(name="ASSOC-1", save=MagicMock(), set=MagicMock())
		meta = MagicMock()
		meta.get_field.side_effect = lambda fieldname: SimpleNamespace(
			fieldtype="Int" if fieldname == "anos_afastamento" else "Data"
		)
		alteracoes = {
			"anos_afastamento": 2,
			"tipo_guarda": "Unilateral",
			"telefone": "+5511999999999",
			"equipe": "Lobo",
		}

		with (
			patch.object(members_portal, "_can_manage_member", return_value=True),
			patch.object(members_portal, "_is_linked_responsavel", return_value=False),
			patch.object(members_portal.frappe, "get_doc", return_value=doc),
			patch.object(members_portal.frappe, "get_meta", return_value=meta),
			patch.object(members_portal.frappe, "parse_json", return_value=alteracoes),
			patch.object(members_portal.frappe.db, "commit"),
			patch.object(
				members_portal.frappe, "session", SimpleNamespace(user="gestor@example.com"), create=True
			),
		):
			result = members_portal.update_member("ASSOC-1", "{}")

		self.assertEqual(result["applied"], {"anos_afastamento": 2, "tipo_guarda": "Unilateral"})
		doc.save.assert_called_once_with(ignore_permissions=False)
