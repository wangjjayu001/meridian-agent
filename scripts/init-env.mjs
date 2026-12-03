import fs from 'node:fs/promises';
import crypto from 'node:crypto';

const target = new URL('../deploy/.env', import.meta.url);
const values = {
  CLOUDAI_DB_PASSWORD: crypto.randomBytes(32).toString('hex'),
  CLOUDAI_MYSQL_ROOT_PASSWORD: crypto.randomBytes(32).toString('hex'),
  CLOUDAI_SECRET: crypto.randomBytes(32).toString('hex'),
  CLOUDAI_INTERNAL_TOKEN: crypto.randomBytes(32).toString('hex'),
  CLOUDAI_PUBLIC_URL: 'http://127.0.0.1:5573',
  CLOUDAI_WEB_PORT: '5573',
};
try {
  await fs.writeFile(target, Object.entries(values).map(([key, value]) => `${key}=${value}`).join('\n') + '\n', { flag: 'wx', mode: 0o600 });
  console.log('Created deploy/.env with random secrets. Keep this file private and back it up.');
} catch (error) {
  if (error.code !== 'EEXIST') throw error;
  console.log('deploy/.env already exists; preserved without changes.');
}
