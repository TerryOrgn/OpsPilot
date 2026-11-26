import os
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, MagicMock, patch
import db

class ProxyConnectionTests(unittest.TestCase):
    def test_proxy_remote_dns_and_ca_file(self):
        env = dict(MYSQL_HOST='db.example', MYSQL_USER='test', MYSQL_PASSWORD='test',
                   MYSQL_DATABASE='opspilot_test', OPSPILOT_EXPECTED_DATABASE='opspilot_test',
                   OPSPILOT_MYSQL_PROXY_HOST='127.0.0.1', OPSPILOT_MYSQL_PROXY_PORT='7897',
                   OPSPILOT_MYSQL_TLS='1', OPSPILOT_MYSQL_CA_FILE='/example/ca.pem')
        connection = MagicMock()
        connection.cursor.return_value.__enter__.return_value.fetchone.return_value = {'db':'opspilot_test'}
        with patch.dict(os.environ, env, clear=True), patch('db.ssl.create_default_context') as context, patch('db.pymysql.connect', return_value=connection) as connect, patch.dict('sys.modules', {'socks': Mock()}) as modules:
            proxy = modules['socks']
            result = db.get_connection()
            self.assertIs(result, connection)
            context.assert_called_once_with(cafile='/example/ca.pem')
            proxy.create_connection.assert_called_once_with(
                ('db.example',3306), timeout=5, proxy_type=proxy.SOCKS5,
                proxy_addr='127.0.0.1', proxy_port=7897, proxy_rdns=True)
            self.assertTrue(connect.call_args.kwargs['defer_connect'])
            connection.connect.assert_called_once_with(sock=proxy.create_connection.return_value)
            connection.connect.side_effect = ssl.SSLError('handshake failed')
            with self.assertRaises(ssl.SSLError):
                db.get_connection()
            proxy.create_connection.return_value.close.assert_called_once()
            connection.close.assert_called_once()
