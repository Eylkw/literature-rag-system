# TextWeaver 软件著作权登记 — 源代码文档

> **说明**：本文档为软著申请所需“源代码前 30 页 + 后 30 页”材料。
> - 每页 50 行，共 60 页，合计 3000 行
> - 完整源代码总行数：24397 行（取自 `backend/src` 与 `frontend/src`，已排除测试与 generated 文件）
> - 文件按路径字典序拼接，文件之间以 `// ===== File: <path> =====` 注释行分隔
> - 提交前请转换为 PDF 或 Word，并在每页页眉处标注「软件全称 V1.0」
> - 中国版权保护中心要求每页不少于 50 行，本文档严格满足

---

## 第一部分：源代码前 30 页（第 1 – 1500 行）

```
// ===== File: backend/src/app.ts =====
import express from 'express';
import cors from 'cors';
import path from 'node:path';
import authRouter from './routes/auth';
import projectsRouter from './routes/projects';
import styleRecognitionRouter from './routes/style-recognition';
import tocRouter from './routes/toc';
import nodesRouter from './routes/nodes';
import exportRouter from './routes/export';
import referencesRouter from './routes/references';
import draftRouter from './routes/ai-draft';

const app = express();

// Middleware
app.use(cors({
  origin: (origin, callback) => {
    // 允许无 origin 的请求（如 curl）、所有 localhost/127.0.0.1 端口、内网 IP 和环境变量指定的 URL
    if (!origin ||
        /^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(origin) ||
        /^http:\/\/192\.168\.\d+\.\d+:\d+$/.test(origin) ||
        origin === process.env.FRONTEND_URL) {
      callback(null, true);
    } else {
      callback(new Error('Not allowed by CORS'));
    }
  },
}));
app.use(express.json({ limit: '10mb' }));
app.use(express.urlencoded({ extended: true }));
app.use('/uploads', express.static(path.join(process.cwd(), 'uploads')));

// Routes
app.use('/api/auth', authRouter);
app.use('/api/projects', projectsRouter);
app.use('/api/style-recognition', styleRecognitionRouter);
app.use('/api/toc', tocRouter);
app.use('/api/nodes', nodesRouter);
app.use('/api/export', exportRouter);
app.use('/api/references', referencesRouter);
app.use('/api/ai', draftRouter);

// API root endpoint
app.get('/api', (req, res) => {
  res.json({ message: 'TextWeaver API' });
});

// Health check endpoint
app.get('/health', (req, res) => {
  res.json({ status: 'ok', timestamp: new Date().toISOString() });
});

// Error handling middleware
app.use((err: Error, req: express.Request, res: express.Response, next: express.NextFunction) => {
  console.error(err.stack);
  res.status(500).json({ error: 'Internal server error' });
});

export default app;


// ===== File: backend/src/lib/aliyun-sms.ts =====
import Core from '@alicloud/pop-core';
import { assertSmsProviderConfigured, SmsConfig } from './sms-config';

export interface SendSmsInput {
  phone: string;
  code: string;
  config: SmsConfig;
}

export interface SendSmsResult {
  dryRun: boolean;
  requestId?: string;
}

export async function sendSmsCode({ phone, code, config }: SendSmsInput): Promise<SendSmsResult> {
  if (config.dryRun) {
    console.log(`[sms:dry-run] phone=${phone} code=${code}`);
    return { dryRun: true };
  }

  assertSmsProviderConfigured(config);

  const client = new Core({
    accessKeyId: config.accessKeyId!,
    accessKeySecret: config.accessKeySecret!,
    endpoint: `https://${config.endpoint}`,
    apiVersion: '2017-05-25',
  });

  const response = await client.request('SendSms', {
    PhoneNumbers: phone,
    SignName: config.signName!,
    TemplateCode: config.templateCode!,
    TemplateParam: JSON.stringify({ [config.templateParamKey]: code }),
  }, { method: 'POST' }) as {
    Code?: string;
    Message?: string;
    RequestId?: string;
  };

  if (response.Code !== 'OK') {
    throw new Error(response.Message || '短信发送失败');
  }

  return { dryRun: false, requestId: response.RequestId };
}


// ===== File: backend/src/lib/auth.ts =====
import bcrypt from 'bcrypt';
import jwt, { SignOptions } from 'jsonwebtoken';

const JWT_SECRET = process.env.JWT_SECRET || 'dev-secret-change-in-production';
const JWT_EXPIRES_IN = process.env.JWT_EXPIRES_IN || '7d';
const BCRYPT_ROUNDS = 10;

export interface JwtPayload {
  userId: string;
}

export async function hashPassword(password: string): Promise<string> {
  return bcrypt.hash(password, BCRYPT_ROUNDS);
}

export async function comparePassword(
  password: string,
  hash: string
): Promise<boolean> {
  return bcrypt.compare(password, hash);
}

export function signToken(payload: JwtPayload): string {
  const options: SignOptions = { expiresIn: JWT_EXPIRES_IN as SignOptions['expiresIn'] };
  return jwt.sign(payload, JWT_SECRET, options);
}

export function verifyToken(token: string): JwtPayload {
  return jwt.verify(token, JWT_SECRET) as JwtPayload;
}

export function validateEmail(email: string): boolean {
  const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  return emailRegex.test(email);
}

export function validatePhone(phone: string): boolean {
  return /^1[3-9]\d{9}$/.test(phone);
}

export function validatePassword(password: string): { valid: boolean; error?: string } {
  if (password.length < 8) {
    return { valid: false, error: '密码至少需要 8 位' };
  }
  return { valid: true };
}


// ===== File: backend/src/lib/dashscope-embedding.ts =====
import 'dotenv/config';

const DASHSCOPE_API_KEY = process.env.DASHSCOPE_API_KEY;
const DASHSCOPE_BASE_URL = 'https://dashscope.aliyuncs.com/api/v1/services/embeddings/text-embedding/text-embedding';
const DASHSCOPE_EMBEDDING_TIMEOUT_MS = 60_000;
const DASHSCOPE_MAX_INPUT_LENGTH = 8192;
const EMPTY_EMBEDDING_TEXT = '[empty]';

interface EmbeddingItem {
  embedding: number[];
  text_index: number;
}

interface EmbeddingResponse {
  output: {
    embeddings: EmbeddingItem[];
  };
  usage: {
    total_tokens: number;
  };
  request_id: string;
}

const BATCH_SIZE = 10; // DashScope text-embedding-v4 max batch size

function normalizeEmbeddingText(text: string): string {
  const normalized = String(text ?? '').replace(/\s+/g, ' ').trim();
  return (normalized || EMPTY_EMBEDDING_TEXT).slice(0, DASHSCOPE_MAX_INPUT_LENGTH);
}

async function fetchBatch(texts: string[], dimension: number): Promise<number[][]> {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), DASHSCOPE_EMBEDDING_TIMEOUT_MS);
  const safeTexts = texts.map(normalizeEmbeddingText);

  let response: Response;
  try {
    response = await fetch(DASHSCOPE_BASE_URL, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${DASHSCOPE_API_KEY}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        model: 'text-embedding-v4',
        input: { texts: safeTexts },
        parameters: { dimension },
      }),
      signal: controller.signal,
    });
  } catch (error) {
    if (error instanceof Error && error.name === 'AbortError') {
      throw new Error(`Dashscope embedding request timed out after ${DASHSCOPE_EMBEDDING_TIMEOUT_MS}ms`);
    }
    throw error;
  } finally {
    clearTimeout(timeoutId);
  }

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`Dashscope embedding request failed (${response.status}): ${errorText}`);
  }

  const data = (await response.json()) as EmbeddingResponse;
  if (!data.output?.embeddings) {
    throw new Error('Invalid response from Dashscope API');
  }

  return data.output.embeddings
    .sort((a: EmbeddingItem, b: EmbeddingItem) => a.text_index - b.text_index)
    .map((item: EmbeddingItem) => item.embedding);
}

export async function generateEmbeddings(
  texts: string[],
  dimension: number = 1536
): Promise<number[][]> {
  if (!DASHSCOPE_API_KEY) {
    throw new Error('DASHSCOPE_API_KEY is not set in environment variables');
  }

  const results: number[][] = [];
  for (let i = 0; i < texts.length; i += BATCH_SIZE) {
    const batch = texts.slice(i, i + BATCH_SIZE);
    const batchResults = await fetchBatch(batch, dimension);
    results.push(...batchResults);
  }
  return results;
}

export async function generateQueryEmbedding(text: string, dimension: number = 1536): Promise<number[]> {
  const embeddings = await generateEmbeddings([text], dimension);
  return embeddings[0];
}


// ===== File: backend/src/lib/dashscope-rewrite.ts =====
import 'dotenv/config';

const DASHSCOPE_CHAT_URL = process.env.OPENAI_BASE_URL || 'https://vtok.ai/v1';
const DASHSCOPE_REWRITE_TIMEOUT_MS = 180_000;

interface RewriteResult {
  content: string;
}

interface DashscopeRewriteResponse {
  choices?: Array<{
    message?: {
      content?: unknown;
    };
  }>;
}

function extractRewriteContent(payload: unknown): string {
  if (!payload || typeof payload !== 'object') {
    throw new Error('Invalid response from DashScope rewrite API');
  }

  const data = payload as DashscopeRewriteResponse;
  const content = data.choices?.[0]?.message?.content;

  if (typeof content !== 'string' || !content.trim()) {
    throw new Error('Invalid response from DashScope rewrite API');
  }

  return content.trim();
}

export async function rewriteNodeContentWithDeepseek(input: {
  originalContent: string;
  instruction: string;
}): Promise<RewriteResult> {
  const apiKey = process.env.OPENAI_API_KEY || process.env.DASHSCOPE_API_KEY;
  if (!apiKey) {
    throw new Error('OPENAI_API_KEY or DASHSCOPE_API_KEY is not set in environment variables');
  }

  const userPrompt = `原文：\n${input.originalContent}\n\n修改意见：\n${input.instruction}\n\n请输出改写后的完整文本，不要解释。`;

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), DASHSCOPE_REWRITE_TIMEOUT_MS);

  let response: Response;
  try {
    response = await fetch(`${DASHSCOPE_CHAT_URL}/chat/completions`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${apiKey}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        model: 'deepseek-v3.2',
        messages: [{ role: 'user', content: userPrompt }],
        stream: false,
      }),
      signal: controller.signal,
    });
  } catch (error) {
    if (error instanceof Error && error.name === 'AbortError') {
      throw new Error(`DashScope rewrite request timed out after ${DASHSCOPE_REWRITE_TIMEOUT_MS}ms`);
    }
    throw error;
  } finally {
    clearTimeout(timeoutId);
  }

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`DashScope rewrite request failed (${response.status}): ${errorText}`);
  }

  const data: unknown = await response.json();
  return { content: extractRewriteContent(data) };
}


// ===== File: backend/src/lib/prisma.ts =====
import { PrismaClient } from '@prisma/client';
import { PrismaPg } from '@prisma/adapter-pg';
import { Pool } from 'pg';
import dotenv from 'dotenv';

dotenv.config();

if (!process.env.DATABASE_URL) {
  throw new Error('DATABASE_URL environment variable is not set');
}

const pool = new Pool({ connectionString: process.env.DATABASE_URL });

pool.on('error', (err) => {
  console.error('Unexpected database pool error:', err);
});

const adapter = new PrismaPg(pool);
const prisma = new PrismaClient({ adapter });

export default prisma;


// ===== File: backend/src/lib/referral-code.ts =====
import crypto from 'crypto';

const REFERRAL_CODE_LENGTH = 6;
const CHARSET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789';

export function generateReferralCode(): string {
  const bytes = crypto.randomBytes(REFERRAL_CODE_LENGTH);
  let code = '';
  for (let i = 0; i < REFERRAL_CODE_LENGTH; i++) {
    code += CHARSET[bytes[i] % CHARSET.length];
  }
  return code;
}

export async function generateUniqueReferralCode(
  checkExists: (code: string) => Promise<boolean>
): Promise<string> {
  const MAX_RETRIES = 10;

  for (let i = 0; i < MAX_RETRIES; i++) {
    const code = generateReferralCode();
    const exists = await checkExists(code);
    if (!exists) {
      return code;
    }
  }

  throw new Error('Failed to generate unique referral code after max retries');
}


// ===== File: backend/src/lib/sms-config.ts =====
export interface SmsConfig {
  accessKeyId?: string;
  accessKeySecret?: string;
  signName?: string;
  templateCode?: string;
  endpoint: string;
  templateParamKey: string;
  dryRun: boolean;
  codeTtlSeconds: number;
  resendIntervalSeconds: number;
  phoneHourlyLimit: number;
  ipHourlyLimit: number;
  maxVerifyAttempts: number;
  initialBalance: number;
}

export function parseBoolean(value: string | undefined, fallback: boolean): boolean {
  if (value === undefined) return fallback;
  return value.toLowerCase() === 'true';
}

export function parsePositiveInt(value: string | undefined, fallback: number): number {
  if (!value) return fallback;
  const parsed = Number.parseInt(value, 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

export function getSmsConfig(): SmsConfig {
  return {
    accessKeyId: process.env.ALIYUN_SMS_ACCESS_KEY_ID,
    accessKeySecret: process.env.ALIYUN_SMS_ACCESS_KEY_SECRET,
    signName: process.env.ALIYUN_SMS_SIGN_NAME,
    templateCode: process.env.ALIYUN_SMS_TEMPLATE_CODE,
    endpoint: process.env.ALIYUN_SMS_ENDPOINT || 'dysmsapi.aliyuncs.com',
    templateParamKey: process.env.ALIYUN_SMS_TEMPLATE_PARAM_KEY || 'code',
    dryRun: parseBoolean(process.env.ALIYUN_SMS_DRY_RUN, false),
    codeTtlSeconds: parsePositiveInt(process.env.SMS_CODE_TTL_SECONDS, 300),
    resendIntervalSeconds: parsePositiveInt(process.env.SMS_CODE_RESEND_INTERVAL_SECONDS, 60),
    phoneHourlyLimit: parsePositiveInt(process.env.SMS_CODE_PHONE_HOURLY_LIMIT, 5),
    ipHourlyLimit: parsePositiveInt(process.env.SMS_CODE_IP_HOURLY_LIMIT, 20),
    maxVerifyAttempts: parsePositiveInt(process.env.SMS_CODE_MAX_VERIFY_ATTEMPTS, 5),
    initialBalance: parsePositiveInt(process.env.PHONE_REGISTER_INITIAL_BALANCE, 100),
  };
}

export function assertSmsProviderConfigured(config: SmsConfig): void {
  if (config.dryRun) return;
  if (!config.accessKeyId || !config.accessKeySecret || !config.signName || !config.templateCode) {
    throw new Error('阿里云短信配置不完整');
  }
}


// ===== File: backend/src/lib/sms-verification.ts =====
import crypto from 'crypto';
import prisma from './prisma';
import { sendSmsCode } from './aliyun-sms';
import { SmsConfig } from './sms-config';

export enum SmsPurpose {
  Login = 'login',
  Register = 'register',
}

interface CreateSmsInput {
  phone: string;
  purpose: SmsPurpose;
  ip?: string;
  config: SmsConfig;
}

interface ConsumeSmsInput {
  phone: string;
  purpose: SmsPurpose;
  code: string;
  config: SmsConfig;
}

export interface CreateSmsResult {
  id: string;
  dryRunCode?: string;
}

function generateCode(): string {
  return crypto.randomInt(0, 1_000_000).toString().padStart(6, '0');
}

function hashCode(phone: string, purpose: SmsPurpose, code: string): string {
  return crypto
    .createHash('sha256')
    .update(`${phone}:${purpose}:${code}`)
    .digest('hex');
}

function oneHourAgo(): Date {
  return new Date(Date.now() - 60 * 60 * 1000);
}

export async function createAndSendSmsCode(input: CreateSmsInput): Promise<CreateSmsResult> {
  const since = oneHourAgo();
  const latest = await prisma.smsVerificationCode.findFirst({
    where: { phone: input.phone, purpose: input.purpose },
    orderBy: { createdAt: 'desc' },
  });

  if (latest && Date.now() - latest.createdAt.getTime() < input.config.resendIntervalSeconds * 1000) {
    throw new Error('验证码发送过于频繁');
  }

  const phoneCount = await prisma.smsVerificationCode.count({
    where: { phone: input.phone, createdAt: { gte: since } },
  });
  if (phoneCount >= input.config.phoneHourlyLimit) {
    throw new Error('该手机号发送次数过多，请稍后再试');
  }

  if (input.ip) {
    const ipCount = await prisma.smsVerificationCode.count({
      where: { sentIp: input.ip, createdAt: { gte: since } },
    });
    if (ipCount >= input.config.ipHourlyLimit) {
      throw new Error('当前网络发送次数过多，请稍后再试');
    }
  }

  const code = generateCode();
  const created = await prisma.smsVerificationCode.create({
    data: {
      phone: input.phone,
      purpose: input.purpose,
      codeHash: hashCode(input.phone, input.purpose, code),
      expiresAt: new Date(Date.now() + input.config.codeTtlSeconds * 1000),
      sentIp: input.ip,
    },
  });

  await sendSmsCode({ phone: input.phone, code, config: input.config });

  return {
    id: created.id,
    dryRunCode: input.config.dryRun ? code : undefined,
  };
}

export async function consumeSmsCode(input: ConsumeSmsInput): Promise<void> {
  const record = await prisma.smsVerificationCode.findFirst({
    where: { phone: input.phone, purpose: input.purpose },
    orderBy: { createdAt: 'desc' },
  });

  if (!record) {
    throw new Error('验证码错误');
  }
  if (record.consumedAt) {
    throw new Error('验证码已使用');
  }
  if (record.expiresAt.getTime() < Date.now()) {
    throw new Error('验证码已过期');
  }
  if (record.attempts >= input.config.maxVerifyAttempts) {
    throw new Error('验证码错误次数过多');
  }

  const expectedHash = hashCode(input.phone, input.purpose, input.code);
  if (record.codeHash !== expectedHash) {
    await prisma.smsVerificationCode.update({
      where: { id: record.id },
      data: { attempts: { increment: 1 } },
    });
    throw new Error('验证码错误');
  }

  await prisma.smsVerificationCode.update({
    where: { id: record.id },
    data: { consumedAt: new Date() },
  });
}


// ===== File: backend/src/middleware/auth.ts =====
import { Request, Response, NextFunction } from 'express';
import { verifyToken } from '../lib/auth';
import prisma from '../lib/prisma';

function extractBearerToken(authHeader?: string): string | null {
  if (!authHeader || !authHeader.startsWith('Bearer ')) return null;
  return authHeader.substring(7);
}

export interface AuthRequest extends Request {
  user?: {
    id: string;
    email: string | null;
    phone: string | null;
    referralCode: string;
  };
}

export async function authMiddleware(
  req: AuthRequest,
  res: Response,
  next: NextFunction
): Promise<void> {
  try {
    const token = extractBearerToken(req.headers.authorization);
    if (!token) {
      res.status(401).json({ error: 'Missing or invalid authorization header' });
      return;
    }

    const payload = verifyToken(token);

    const user = await prisma.user.findUnique({
      where: { id: payload.userId },
      select: { id: true, email: true, phone: true, referralCode: true },
    });

    if (!user) {
      res.status(401).json({ error: 'User not found' });
      return;
    }

    req.user = user;
    next();
  } catch (error) {
    res.status(401).json({ error: 'Invalid or expired token' });
  }
}

export async function authMiddlewareWithQueryToken(
  req: AuthRequest,
  res: Response,
  next: NextFunction
): Promise<void> {
  try {
    const headerToken = extractBearerToken(req.headers.authorization);
    const queryToken = req.query.token as string | undefined;
    const token = headerToken || queryToken;

    if (!token) {
      res.status(401).json({ error: 'Missing or invalid authorization token' });
      return;
    }

    const payload = verifyToken(token);

    const user = await prisma.user.findUnique({
      where: { id: payload.userId },
      select: { id: true, email: true, phone: true, referralCode: true },
    });

    if (!user) {
      res.status(401).json({ error: 'User not found' });
      return;
    }

    req.user = user;
    next();
  } catch (error) {
    res.status(401).json({ error: 'Invalid or expired token' });
  }
}


// ===== File: backend/src/middleware/upload.ts =====
import multer from 'multer';
import { Request } from 'express';

export const STANDARD_MAX_FILE_SIZE_BYTES = 20 * 1024 * 1024;
export const LARGE_DOCX_MAX_FILE_SIZE_BYTES = 60 * 1024 * 1024;

const ALLOWED_MIME_TYPES = [
  'application/pdf',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  'text/plain',
];

const fileFilter = (req: Request, file: Express.Multer.File, cb: multer.FileFilterCallback) => {
  if (ALLOWED_MIME_TYPES.includes(file.mimetype)) {
    cb(null, true);
  } else {
    cb(new Error('Unsupported file type. Only PDF, Word .docx, and plain text files are allowed.'));
  }
};

export const upload = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: LARGE_DOCX_MAX_FILE_SIZE_BYTES },
  fileFilter,
});


// ===== File: backend/src/routes/ai-draft.ts =====
import { Router, Response } from 'express';
import { generateAIDraft } from '../services/ai-draft';
import { authMiddleware, AuthRequest } from '../middleware/auth';
import prisma from '../lib/prisma';

const router = Router();

router.post('/draft', authMiddleware, async (req: AuthRequest, res: Response) => {
  try {
    const { nodeId, content } = req.body;

    if (!nodeId || !content) {
      return res.status(400).json({ error: 'nodeId and content are required' });
    }

    const node = await prisma.node.findUnique({
      where: { id: nodeId },
      select: { projectId: true },
    });
    if (!node) {
      return res.status(404).json({ error: 'Node not found' });
    }

    const project = await prisma.project.findUnique({
      where: { id: node.projectId, ownerId: req.user!.id },
    });
    if (!project) {
      return res.status(403).json({ error: 'Access denied' });
    }

    const result = await generateAIDraft(nodeId, content);
    res.json({ data: result });
  } catch (error: any) {
    console.error('Draft error:', error);
    const errorMessage = error.message || 'Failed to generate AI draft';
    res.status(500).json({ error: errorMessage });
  }
});

export default router;


// ===== File: backend/src/routes/auth.ts =====
import { Router, Request, Response } from 'express';
import prisma from '../lib/prisma';
import { hashPassword, comparePassword, signToken, validateEmail, validatePassword, validatePhone } from '../lib/auth';
import { generateUniqueReferralCode } from '../lib/referral-code';
import { authMiddleware, AuthRequest } from '../middleware/auth';
import { getSmsConfig } from '../lib/sms-config';
import { consumeSmsCode, createAndSendSmsCode, SmsPurpose } from '../lib/sms-verification';

const router = Router();

function toAuthUser(user: {
  id: string;
  email: string | null;
  phone: string | null;
  referralCode: string;
  nickname?: string | null;
  balance?: number;
  createdAt: Date;
}) {
  return {
    id: user.id,
    email: user.email,
    phone: user.phone,
    referralCode: user.referralCode,
    nickname: user.nickname ?? null,
    balance: user.balance ?? 0,
    createdAt: user.createdAt,
  };
}

function getRequestIp(req: Request): string | undefined {
  return req.ip || req.socket.remoteAddress || undefined;
}

router.post('/sms/send', async (req: Request, res: Response) => {
  try {
    const { phone, purpose } = req.body as { phone?: string; purpose?: string };
    if (!phone || !validatePhone(phone)) {
      return res.status(400).json({ error: '手机号格式不正确' });
    }
    if (purpose !== SmsPurpose.Login && purpose !== SmsPurpose.Register) {
      return res.status(400).json({ error: '验证码用途不正确' });
    }

    const existingUser = await prisma.user.findUnique({ where: { phone } });
    if (purpose === SmsPurpose.Register && existingUser) {
      return res.status(409).json({ error: '该手机号已被注册' });
    }
    if (purpose === SmsPurpose.Login && !existingUser) {
      return res.status(404).json({ error: '该手机号尚未注册' });
    }

    const result = await createAndSendSmsCode({
      phone,
      purpose,
      ip: getRequestIp(req),
      config: getSmsConfig(),
    });

    res.json({
      message: '验证码已发送',
      dryRunCode: result.dryRunCode,
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : '验证码发送失败';
    res.status(400).json({ error: message });
  }
});

router.post('/phone/register', async (req: Request, res: Response) => {
  try {
    const { phone, code, referralCode } = req.body as {
      phone?: string;
      code?: string;
      referralCode?: string;
    };
    if (!phone || !validatePhone(phone)) {
      return res.status(400).json({ error: '手机号格式不正确' });
    }
    if (!code || !referralCode) {
      return res.status(400).json({ error: '手机号、验证码和推荐码均为必填项' });
    }

    const existingUser = await prisma.user.findUnique({ where: { phone } });
    if (existingUser) {
      return res.status(409).json({ error: '该手机号已被注册' });
    }

    const referrer = await prisma.user.findUnique({ where: { referralCode } });
    if (!referrer) {
      return res.status(400).json({ error: '推荐码不存在' });
    }

    const config = getSmsConfig();
    await consumeSmsCode({ phone, purpose: SmsPurpose.Register, code, config });

    const newReferralCode = await generateUniqueReferralCode(async (candidate) => {
      const existing = await prisma.user.findUnique({ where: { referralCode: candidate } });
      return !!existing;
    });

    const user = await prisma.user.create({
      data: {
        phone,
        referralCode: newReferralCode,
        referrerId: referrer.id,
        balance: config.initialBalance,
      },
      select: {
        id: true,
        email: true,
        phone: true,
        referralCode: true,
        nickname: true,
        balance: true,
        createdAt: true,
      },
    });

    const token = signToken({ userId: user.id });
    res.status(201).json({ token, user: toAuthUser(user) });
  } catch (error) {
    const message = error instanceof Error ? error.message : '注册失败';
    res.status(400).json({ error: message });
  }
});

router.post('/phone/login', async (req: Request, res: Response) => {
  try {
    const { phone, code } = req.body as { phone?: string; code?: string };
    if (!phone || !validatePhone(phone)) {
      return res.status(400).json({ error: '手机号格式不正确' });
    }
    if (!code) {
      return res.status(400).json({ error: '手机号和验证码均为必填项' });
    }

    const user = await prisma.user.findUnique({
      where: { phone },
      select: {
        id: true,
        email: true,
        phone: true,
        referralCode: true,
        nickname: true,
        balance: true,
        createdAt: true,
      },
    });
    if (!user) {
      return res.status(401).json({ error: '手机号或验证码错误' });
    }

    await consumeSmsCode({ phone, purpose: SmsPurpose.Login, code, config: getSmsConfig() });

    const token = signToken({ userId: user.id });
    res.json({ token, user: toAuthUser(user) });
  } catch (error) {
    const message = error instanceof Error ? error.message : '登录失败';
    res.status(400).json({ error: message });
  }
});

router.post('/register', async (req: Request, res: Response) => {
  try {
    const { email, password, referralCode } = req.body;

    if (!email || !password || !referralCode) {
      return res.status(400).json({ error: '邮箱、密码和推荐码均为必填项' });
    }

    if (!validateEmail(email)) {
      return res.status(400).json({ error: '邮箱格式不正确' });
    }

    const passwordValidation = validatePassword(password);
    if (!passwordValidation.valid) {
      return res.status(400).json({ error: passwordValidation.error });
    }

    const existingUser = await prisma.user.findUnique({ where: { email } });
    if (existingUser) {
      return res.status(409).json({ error: '该邮箱已被注册' });
    }

    const referrer = await prisma.user.findUnique({ where: { referralCode } });
    if (!referrer) {
      return res.status(400).json({ error: '推荐码不存在' });
    }

    const passwordHash = await hashPassword(password);
    const newReferralCode = await generateUniqueReferralCode(async (code) => {
      const existing = await prisma.user.findUnique({ where: { referralCode: code } });
      return !!existing;
    });

    const user = await prisma.user.create({
      data: {
        email,
        passwordHash,
        referralCode: newReferralCode,
        referrerId: referrer.id,
      },
      select: {
        id: true,
        email: true,
        phone: true,
        referralCode: true,
        nickname: true,
        balance: true,
        createdAt: true,
      },
    });

    const token = signToken({ userId: user.id });

    res.status(201).json({ token, user: toAuthUser(user) });
  } catch (error) {
    console.error('Registration error:', error);
    res.status(500).json({ error: '注册失败' });
  }
});

router.post('/login', async (req: Request, res: Response) => {
  try {
    const { username, email, password } = req.body as {
      username?: string;
      email?: string;
      password?: string;
    };
    const identifier = (username ?? email ?? '').trim();

    if (!identifier || !password) {
      return res.status(400).json({ error: '账号和密码均为必填项' });
    }

    const where = validatePhone(identifier)
      ? { phone: identifier }
      : validateEmail(identifier)
        ? { email: identifier }
        : null;

    if (!where) {
      return res.status(401).json({ error: '账号或密码错误' });
    }

    const user = await prisma.user.findUnique({ where });
    if (!user || !user.passwordHash) {
      return res.status(401).json({ error: '账号或密码错误' });
    }

    const isValid = await comparePassword(password, user.passwordHash);
    if (!isValid) {
      return res.status(401).json({ error: '账号或密码错误' });
    }

    const token = signToken({ userId: user.id });

    res.json({
      token,
      user: {
        id: user.id,
        email: user.email,
        phone: user.phone,
        referralCode: user.referralCode,
        nickname: user.nickname,
        balance: user.balance,
        createdAt: user.createdAt,
      },
    });
  } catch (error) {
    console.error('Login error:', error);
    res.status(500).json({ error: '登录失败' });
  }
});

router.get('/me', authMiddleware, async (req: AuthRequest, res: Response) => {
  try {
    const user = await prisma.user.findUnique({
      where: { id: req.user!.id },
      select: { id: true, email: true, referralCode: true, nickname: true, phone: true, balance: true, createdAt: true },
    });

    if (!user) {
      return res.status(404).json({ error: '用户不存在' });
    }

    res.json(user);
  } catch (error) {
    console.error('Get current user error:', error);
    res.status(500).json({ error: '获取用户信息失败' });
  }
});

router.put('/profile', authMiddleware, async (req: AuthRequest, res: Response) => {
  try {
    const { nickname, phone } = req.body;
    const user = await prisma.user.update({
      where: { id: req.user!.id },
      data: {
        nickname: nickname === '' ? null : nickname,
        phone: phone === '' ? null : phone,
      },
      select: { id: true, email: true, referralCode: true, nickname: true, phone: true, balance: true, createdAt: true },
    });
    res.json(user);
  } catch (error) {
    console.error('Update profile error:', error);
    res.status(500).json({ error: '更新个人信息失败' });
  }
});

router.put('/password', authMiddleware, async (req: AuthRequest, res: Response) => {
  try {
    const { currentPassword, newPassword } = req.body;
    if (!currentPassword || !newPassword) {
      return res.status(400).json({ error: '当前密码和新密码均为必填项' });
    }
    const user = await prisma.user.findUnique({ where: { id: req.user!.id } });
    if (!user) {
      return res.status(404).json({ error: '用户不存在' });
    }
    if (!user.passwordHash) {
      return res.status(400).json({ error: '当前账号未设置密码' });
    }
    const isValid = await comparePassword(currentPassword, user.passwordHash);
    if (!isValid) {
      return res.status(400).json({ error: '当前密码错误' });
    }
    const passwordValidation = validatePassword(newPassword);
    if (!passwordValidation.valid) {
      return res.status(400).json({ error: passwordValidation.error });
    }
    const passwordHash = await hashPassword(newPassword);
    await prisma.user.update({ where: { id: req.user!.id }, data: { passwordHash } });
    res.json({ message: '密码已更新' });
  } catch (error) {
    console.error('Update password error:', error);
    res.status(500).json({ error: '修改密码失败' });
  }
});

export default router;


// ===== File: backend/src/routes/export.ts =====
import { Router, Response } from 'express';
import { exportNodeToWord, exportProjectToWord } from '../services/word-exporter';
import { authMiddleware, AuthRequest } from '../middleware/auth';
import prisma from '../lib/prisma';

const router = Router();

router.post('/word/project/:projectId', authMiddleware, async (req: AuthRequest, res: Response) => {
  try {
    const { projectId } = req.params;

    const project = await prisma.project.findUnique({
      where: { id: projectId, ownerId: req.user!.id },
    });
    if (!project) {
      return res.status(403).json({ error: 'Access denied' });
    }

    const buffer = await exportProjectToWord(projectId);

    res.setHeader('Content-Type', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document');
    res.setHeader('Content-Disposition', `attachment; filename="project-${projectId}.docx"`);
    res.send(buffer);
  } catch (error) {
    console.error(`Failed to export project ${req.params.projectId}:`, error);
    if (error instanceof Error && error.message === 'Project not found') {
      return res.status(404).json({ error: 'Project not found' });
    }
    res.status(500).json({ error: 'Failed to export document' });
  }
});

router.post('/word/:nodeId', authMiddleware, async (req: AuthRequest, res: Response) => {
  try {
    const { nodeId } = req.params;

    const node = await prisma.node.findUnique({
      where: { id: nodeId },
      select: { projectId: true },
    });
    if (!node) {
      return res.status(404).json({ error: 'Node not found' });
    }

    const project = await prisma.project.findUnique({
      where: { id: node.projectId, ownerId: req.user!.id },
    });
    if (!project) {
      return res.status(403).json({ error: 'Access denied' });
    }

    const buffer = await exportNodeToWord(nodeId);

    res.setHeader('Content-Type', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document');
    res.setHeader('Content-Disposition', `attachment; filename="export-${nodeId}.docx"`);
    res.send(buffer);
  } catch (error) {
    console.error(`Failed to export node ${req.params.nodeId}:`, error);
    if (error instanceof Error && error.message === 'Node not found') {
      return res.status(404).json({ error: 'Node not found' });
    }
    res.status(500).json({ error: 'Failed to export document' });
  }
});

export default router;


// ===== File: backend/src/routes/nodes.ts =====
import { Router, Response } from 'express';
import prisma from '../lib/prisma';
import { generateNodeContent, generateNodeContentStream } from '../services/content-generator';
import { authMiddleware, authMiddlewareWithQueryToken, AuthRequest } from '../middleware/auth';
import { rewriteNodeContentWithDeepseek } from '../lib/dashscope-rewrite';
import { generateSlashAi, REQUIRED_SELECTION_TASKS, SLASH_TASKS, type SlashApplyMode, type SlashTaskType } from '../services/slash-ai';

const router = Router();

const REWRITE_INSTRUCTION_MAX_LENGTH = 500;
const SLASH_PROMPT_MAX_LENGTH = 2000;
const SLASH_NODE_CONTENT_MAX_LENGTH = 120_000;

const SLASH_COMMAND_TASKS: Record<string, SlashTaskType> = {
  'ai-image': 'image',
  'ai-table': 'table',
  'ai-chart': 'chart',
  'ai-code': 'code',
  'ai-formula': 'formula',
  'ai-mindmap': 'mindmap',
  'ai-flowchart': 'flowchart',
  'ai-rewrite': 'rewrite',
  'ai-shorten': 'shorten',
  'ai-expand': 'expand',
  'ai-polish': 'polish',
  'ai-translate': 'translate',
};

const REQUIRED_SELECTION_COMMANDS = new Set([
  'ai-rewrite',
  'ai-shorten',
  'ai-expand',
  'ai-polish',
  'ai-translate',
]);

function normalizeApplyMode(value: unknown, hasSelection: boolean): SlashApplyMode {
  if (value === 'replace-selection' || value === 'insert-after-selection' || value === 'insert-at-cursor') {
    return value;
  }
  return hasSelection ? 'insert-after-selection' : 'insert-at-cursor';
}

async function streamNodeGeneration(
  req: AuthRequest,
  res: Response,
  nodeId: string,
  additionalContext?: string
) {
  const existing = await prisma.node.findUnique({
    where: { id: nodeId },
    select: { id: true, projectId: true },
  });
  if (!existing) {
    res.status(404).json({ error: 'Node not found' });
    return;
  }

  const project = await prisma.project.findUnique({
    where: { id: existing.projectId, ownerId: req.user!.id },
  });
  if (!project) {
    res.status(403).json({ error: 'Access denied' });
    return;
  }

  res.setHeader('Content-Type', 'text/event-stream');
  res.setHeader('Cache-Control', 'no-cache');
  res.setHeader('Connection', 'keep-alive');
  res.flushHeaders();

  const controller = new AbortController();
  res.on('close', () => {
    if (!res.writableEnded) {
      controller.abort();
    }
  });

  try {
    await prisma.node.update({ where: { id: nodeId }, data: { status: 'generating' } });

    const content = await generateNodeContentStream(nodeId, res, additionalContext, controller.signal);

    await prisma.node.update({ where: { id: nodeId }, data: { content, status: 'completed' } });

    res.write(`data: ${JSON.stringify({ done: true, content })}\n\n`);
    res.end();
  } catch (error) {
    console.error(`Failed to stream content for node ${nodeId}:`, error);
    await prisma.node.update({ where: { id: nodeId }, data: { status: 'error' } }).catch(() => {});
    if (!res.headersSent) {
      res.status(500).json({ error: 'Failed to generate content' });
    } else if (!res.writableEnded) {
      res.write(`data: ${JSON.stringify({ error: 'Generation failed' })}\n\n`);
      res.end();
    }
  }
}

router.get('/project/:projectId', authMiddleware, async (req: AuthRequest, res: Response) => {
  try {
    const { projectId } = req.params;

    const project = await prisma.project.findUnique({
      where: { id: projectId, ownerId: req.user!.id },
    });
    if (!project) {
      return res.status(403).json({ error: 'Access denied' });
    }

    const nodes = await prisma.node.findMany({
      where: { projectId },
      orderBy: [{ level: 'asc' }, { order: 'asc' }],
    });
    res.json({ data: { nodes } });
  } catch (error) {
    console.error('Failed to get nodes:', error);
    res.status(500).json({ error: 'Failed to get nodes' });
  }
});

router.get('/:nodeId', authMiddleware, async (req: AuthRequest, res: Response) => {
  try {
    const { nodeId } = req.params;

    const node = await prisma.node.findUnique({
      where: { id: nodeId },
      select: { id: true, projectId: true, parentId: true, title: true, level: true, order: true, content: true, prompt: true, styleTemplate: true, referenceText: true, status: true, createdAt: true, updatedAt: true },
    });
    if (!node) return res.status(404).json({ error: 'Node not found' });

    const project = await prisma.project.findUnique({
      where: { id: node.projectId, ownerId: req.user!.id },
    });
    if (!project) {
      return res.status(403).json({ error: 'Access denied' });
    }

    res.json({ data: node });
  } catch (error) {
    console.error('Failed to get node:', error);
    res.status(500).json({ error: 'Failed to get node' });
  }
});

router.post('/:nodeId/generate', authMiddleware, async (req: AuthRequest, res: Response) => {
  try {
    const { nodeId } = req.params;
    const { additionalContext } = req.body;

    const existing = await prisma.node.findUnique({
      where: { id: nodeId },
      select: { id: true, projectId: true },
    });
    if (!existing) return res.status(404).json({ error: 'Node not found' });

    const project = await prisma.project.findUnique({
      where: { id: existing.projectId, ownerId: req.user!.id },
    });
    if (!project) {
      return res.status(403).json({ error: 'Access denied' });
    }

    await prisma.node.update({
      where: { id: nodeId },
      data: { status: 'generating' },
    });

    const content = await generateNodeContent(nodeId, additionalContext);

    const updated = await prisma.node.update({
      where: { id: nodeId },
      data: { content, status: 'completed' },
    });

    res.json({ data: updated });
  } catch (error) {
    console.error(`Failed to generate content for node ${req.params.nodeId}:`, error);
    await prisma.node.update({
      where: { id: req.params.nodeId },
      data: { status: 'error' },
    }).catch(() => {});
    res.status(500).json({ error: 'Failed to generate content' });
  }
});

// GET /api/nodes/:nodeId/generate/stream — SSE 流式生成
router.get('/:nodeId/generate/stream', authMiddlewareWithQueryToken, async (req: AuthRequest, res: Response) => {
  const { nodeId } = req.params;
  const { additionalContext } = req.query;

  await streamNodeGeneration(req, res, nodeId, additionalContext as string | undefined);
});

// POST /api/nodes/:nodeId/generate/stream — 支持 Authorization header 和 JSON body 的 SSE 流式生成
router.post('/:nodeId/generate/stream', authMiddleware, async (req: AuthRequest, res: Response) => {
  const { nodeId } = req.params;
  const { additionalContext } = req.body;

  await streamNodeGeneration(req, res, nodeId, typeof additionalContext === 'string' ? additionalContext : undefined);
});

router.post('/:nodeId/rewrite', authMiddleware, async (req: AuthRequest, res: Response) => {
  try {
    const { nodeId } = req.params;
    const instruction = String(req.body?.instruction || '').trim();

    if (!instruction) {
      return res.status(400).json({ error: 'instruction is required' });
    }

    if (instruction.length > REWRITE_INSTRUCTION_MAX_LENGTH) {
      return res.status(400).json({ error: `instruction must be at most ${REWRITE_INSTRUCTION_MAX_LENGTH} characters` });
    }

    const node = await prisma.node.findUnique({
      where: { id: nodeId },
      select: { id: true, projectId: true, content: true },
    });

    if (!node) return res.status(404).json({ error: 'Node not found' });

    const project = await prisma.project.findUnique({
      where: { id: node.projectId, ownerId: req.user!.id },
    });
    if (!project) return res.status(403).json({ error: 'Access denied' });

    const originalContent = String(node.content || '').trim();
    if (!originalContent) {
      return res.status(400).json({ error: 'Node content is empty' });
    }

    const rewritten = await rewriteNodeContentWithDeepseek({
      originalContent,
      instruction,
    });

    return res.json({
      data: {
        nodeId,
        originalContent,
        rewrittenContent: rewritten.content,
      },
    });
  } catch (error) {
    console.error(`Failed to rewrite node ${req.params.nodeId}:`, error);
    return res.status(500).json({ error: 'Failed to rewrite node content' });
  }
});

router.post('/:nodeId/slash-generate', authMiddleware, async (req: AuthRequest, res: Response) => {
  try {
    const { nodeId } = req.params;
    const commandId = String(req.body?.commandId || '').trim();
    const taskType = String(req.body?.taskType || '').trim() as SlashTaskType;
    const prompt = String(req.body?.prompt || '').trim();
    const selection = typeof req.body?.selection === 'string' ? req.body.selection.trim() : '';
    const requestNodeContent = typeof req.body?.nodeContent === 'string' ? req.body.nodeContent : undefined;
    const cursorContextBefore = typeof req.body?.cursorContextBefore === 'string' ? req.body.cursorContextBefore : undefined;
    const cursorContextAfter = typeof req.body?.cursorContextAfter === 'string' ? req.body.cursorContextAfter : undefined;
    const hasSelection = selection.length > 0;
    const applyMode = normalizeApplyMode(req.body?.applyMode, hasSelection);

    if (!commandId) {
      return res.status(400).json({ error: 'commandId is required' });
    }

    if (!taskType) {
      return res.status(400).json({ error: 'taskType is required' });
    }

    if (!SLASH_TASKS.has(taskType)) {
      return res.status(400).json({ error: 'Invalid taskType' });
    }

    const expectedTaskType = SLASH_COMMAND_TASKS[commandId];
    if (!expectedTaskType) {
      return res.status(400).json({ error: 'Invalid commandId' });
    }

    if (expectedTaskType !== taskType) {
      return res.status(400).json({ error: 'commandId does not match taskType' });
    }

    if ((REQUIRED_SELECTION_TASKS.has(taskType) || REQUIRED_SELECTION_COMMANDS.has(commandId)) && !hasSelection) {
      return res.status(400).json({ error: '请先选中文字再执行该命令' });
    }

    if (!prompt && taskType === 'image') {
      return res.status(400).json({ error: '请输入生成要求' });
    }

    if (prompt.length > SLASH_PROMPT_MAX_LENGTH) {
      return res.status(400).json({ error: `prompt must be at most ${SLASH_PROMPT_MAX_LENGTH} characters` });
    }

    if (requestNodeContent && requestNodeContent.length > SLASH_NODE_CONTENT_MAX_LENGTH) {
      return res.status(400).json({ error: `nodeContent must be at most ${SLASH_NODE_CONTENT_MAX_LENGTH} characters` });
    }

    const node = await prisma.node.findUnique({
      where: { id: nodeId },
      select: { id: true, projectId: true, title: true, content: true },
    });

    if (!node) return res.status(404).json({ error: 'Node not found' });

    const project = await prisma.project.findUnique({
      where: { id: node.projectId, ownerId: req.user!.id },
    });
    if (!project) return res.status(403).json({ error: 'Access denied' });

    const result = await generateSlashAi({
      commandId,
      taskType,
      prompt,
      selection,
      nodeTitle: node.title,
      nodeContent: requestNodeContent ?? node.content ?? '',
      cursorContextBefore,
      cursorContextAfter,
      applyMode,
      userId: req.user!.id,
      projectId: node.projectId,
      nodeId,
      imageOptions: req.body?.imageOptions,
    });

    return res.json({ data: result });
  } catch (error) {
    const message = error instanceof Error ? error.message : 'Slash generation failed';
    console.error(`Failed to generate slash output for node ${req.params.nodeId}:`, error);

    if (/(IMAGE_OPENAI_API_KEY|SEEDREAM_API_KEY).*not set/i.test(message)) {
      return res.status(503).json({ error: '生图服务未配置，请设置 IMAGE_OPENAI_API_KEY 或 SEEDREAM_API_KEY' });
    }
    if (/Aliyun OSS image storage is not configured/i.test(message)) {
      return res.status(503).json({ error: '图片存储服务未配置，请设置 Aliyun OSS 配置' });
    }
    if (/Aliyun OSS upload failed/i.test(message)) {
      return res.status(502).json({ error: '图片上传 OSS 失败，请稍后重试' });
    }
    if (/InvalidEndpointOrModel|model or endpoint .* does not exist|not have access to it/i.test(message)) {
      return res.status(502).json({ error: 'Seedream 模型不可用，请检查模型 ID 是否正确并确认已开通权限' });
    }
    if (/Invalid .*image|prompt is required|is required/i.test(message)) {
      return res.status(400).json({ error: message });
    }
    if (/timed out/i.test(message)) {
      return res.status(504).json({ error: '图片生成耗时较长，请降低画质或稍后重试' });
    }
    if (/\(401\)/.test(message)) {
      return res.status(502).json({ error: '图片生成服务鉴权失败，请检查生图 API Key' });
```

---

## 第二部分：源代码后 30 页（第 22898 – 24397 行）

```
        doc.pageIndexStatus === 'pending' ||
        doc.pageIndexStatus === 'processing'
      ) ? 3000 : false;
    },
  });

  const uploadMutation = useMutation({
    mutationFn: (file: File) => uploadReference(projectId!, file),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['references', projectId] });
      setUploading(false);
      toast.success('文献上传成功');
    },
    onError: () => {
      setUploading(false);
      toast.error('上传失败');
    },
  });

  const deleteMutation = useMutation({
    mutationFn: deleteReference,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['references', projectId] });
      toast.success('文献已删除');
    },
  });

  const collectionMutation = useMutation({
    mutationFn: () => collectReferences(projectId!),
    onSuccess: (data) => {
      setCollectionJobId(data.jobId);
      setCollectionStatus(null);
      setPollErrorCount(0);
      setActiveView('collection');
    },
    onError: () => {
      toast.error('文献收集启动失败');
    },
  });

  useEffect(() => {
    if (!projectId) return;
    setCollectionResponse(getCachedReferenceCollection(projectId));
    if (collectionViewRequested) {
      setActiveView('collection');
    }
  }, [projectId, collectionViewRequested]);

  // Polling effect for collection job status
  useEffect(() => {
    if (!collectionJobId || !projectId) return;

    let cancelled = false;
    const poll = async () => {
      try {
        const status = await getCollectionStatus(projectId, collectionJobId);
        if (cancelled) return;
        setCollectionStatus(status);
        setPollErrorCount(0);

        if (status.status === 'completed') {
          if (status.result) {
            saveCachedReferenceCollection(projectId, status.result);
            setCollectionResponse(status.result);
          }
          return;
        }
        if (status.status === 'failed') {
          return;
        }
        setTimeout(poll, 2000);
      } catch {
        if (cancelled) return;
        setPollErrorCount((c) => c + 1);
        const currentCount = pollErrorCount + 1;
        if (currentCount < 3) {
          setTimeout(poll, 2000);
        }
      }
    };

    poll();
    return () => { cancelled = true; };
  }, [collectionJobId, projectId]);

  // Recover running job on page load
  useEffect(() => {
    if (!projectId) return;
    (async () => {
      try {
        const res = await apiClient.get(`/references/collect/${projectId}/active`);
        const jobs = res.data;
        if (jobs && jobs.length > 0 && jobs[0].status !== 'completed' && jobs[0].status !== 'failed') {
          setCollectionJobId(jobs[0].jobId);
          setCollectionStatus(jobs[0]);
          setActiveView('collection');
        }
      } catch { /* no active job */ }
    })();
  }, [projectId]);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    uploadMutation.mutate(file);
    e.target.value = '';
  };

  const handleSearch = useCallback(async () => {
    if (!searchQuery.trim() || !projectId) return;
    setActiveSearch(searchQuery.trim());
    setActiveView('library');
    setIsSearching(true);
    try {
      const data = await searchReferences(projectId, searchQuery.trim(), { topK: 10 });
      setSearchResults(data.results);
    } catch {
      toast.error('搜索失败');
    } finally {
      setIsSearching(false);
    }
  }, [searchQuery, projectId]);

  const handleSearchQueryChange = (value: string) => {
    setSearchQuery(value);
    if (!value.trim()) {
      setActiveSearch('');
      setSearchResults([]);
    }
  };

  const handleCollectReferences = () => {
    if (!projectId || collectionMutation.isPending) return;
    setActiveSearch('');
    setSearchResults([]);
    setActiveView('collection');
    collectionMutation.mutate();
  };

  const handleCopy = async (text: string, id: string) => {
    await navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  const showSearch = activeView === 'library' && !!activeSearch;
  const showCollection = activeView === 'collection';
  const collectionResults = collectionResponse?.results ?? [];
  const isCollectionView = showCollection || collectionViewRequested;

  return (
    <div style={{ minHeight: '100vh', backgroundColor: S.bg, color: S.text, fontFamily: font, display: 'flex', flexDirection: 'column' }}>
      <style>{`
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap');
        @keyframes fadeUp { from { transform: translateY(14px); opacity: 0; } to { transform: translateY(0); opacity: 1; } }
        @keyframes spin { to { transform: rotate(360deg); } }
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.5; } }
        .ref-card {
          animation: fadeUp 0.36s cubic-bezier(0.16,1,0.3,1) both;
          transition: all 0.2s cubic-bezier(0.16,1,0.3,1);
        }
        .ref-card:hover {
          transform: translate(-2px, -2px);
          box-shadow: 5px 5px 0 0 #1a1814 !important;
        }
        .ref-card:nth-child(1) { animation-delay: 0.02s; }
        .ref-card:nth-child(2) { animation-delay: 0.05s; }
        .ref-card:nth-child(3) { animation-delay: 0.08s; }
        .ref-card:nth-child(4) { animation-delay: 0.11s; }
        .ref-card:nth-child(5) { animation-delay: 0.14s; }
        .ref-card:nth-child(6) { animation-delay: 0.17s; }
        .references-layout {
          display: grid;
          grid-template-columns: 220px minmax(0, 1fr);
          gap: 20px;
          align-items: start;
        }
        @media (max-width: 860px) {
          .references-layout {
            grid-template-columns: 1fr;
          }
        }
      `}</style>

      <header style={{ borderBottom: `2px solid ${S.border}`, position: 'sticky', top: 0, zIndex: 50, backgroundColor: S.bg }}>
        <div style={{ maxWidth: 1160, margin: '0 auto', padding: '0 40px', height: 64, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
            <button
              onClick={() => navigate(`/project-editor/${projectId}`)}
              style={{
                display: 'flex', alignItems: 'center', gap: 8,
                padding: '8px 14px',
                background: S.surface,
                border: `2px solid ${S.border}`,
                borderRadius: 10,
                color: S.text,
                fontSize: 13,
                fontWeight: 700,
                cursor: 'pointer',
                boxShadow: '2px 2px 0 0 #1a1814',
              }}
            >
              <ArrowLeft size={14} />
              返回项目
            </button>
            <div>
              <h1 style={{ margin: 0, fontSize: 22, fontWeight: 900, letterSpacing: '-0.6px' }}>{isCollectionView ? '文献收集' : '参考文献库'}</h1>
              <p style={{ margin: '2px 0 0', fontSize: 12, color: S.textSub, fontWeight: 600 }}>{isCollectionView ? '基于项目目录联网搜索相关文献' : '上传、检索并复用项目知识片段'}</p>
            </div>
          </div>

          {!isCollectionView && (
          <div>
            <input
              ref={fileInputRef}
              type="file"
              className="hidden"
              accept=".pdf,.docx,.txt"
              onChange={handleFileChange}
              disabled={uploading}
            />
            <button
              onClick={() => fileInputRef.current?.click()}
              disabled={uploading}
              style={{
                display: 'flex', alignItems: 'center', gap: 8,
                padding: '9px 16px',
                background: uploading ? '#e5e3de' : S.accent,
                color: uploading ? '#a8a49e' : '#ffffff',
                border: `2px solid ${uploading ? '#d4d0c8' : S.border}`,
                borderRadius: 10,
                fontSize: 13,
                fontWeight: 700,
                cursor: uploading ? 'not-allowed' : 'pointer',
                boxShadow: uploading ? 'none' : '3px 3px 0 0 #1a1814',
              }}
            >
              {uploading ? <Loader2 size={14} style={{ animation: 'spin 0.8s linear infinite' }} /> : <Upload size={14} />}
              {uploading ? '处理中...' : '上传文献'}
            </button>
          </div>
          )}
        </div>
      </header>

      <main style={{ flex: 1, maxWidth: 1280, margin: '0 auto', padding: '28px 40px 56px', width: '100%', boxSizing: 'border-box' }}>
        <div className="references-layout" style={isCollectionView ? { display: 'block' } : undefined}>
          {!isCollectionView && (
          <aside style={{
            position: 'sticky',
            top: 92,
            display: 'grid',
            gap: 10,
          }}>
            <button
              onClick={() => setActiveView('library')}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 10,
                padding: '12px 14px',
                background: activeView === 'library' ? S.accent : S.surface,
                color: activeView === 'library' ? '#ffffff' : S.text,
                border: `2px solid ${S.border}`,
                borderRadius: 10,
                fontSize: 13,
                fontWeight: 800,
                cursor: 'pointer',
                boxShadow: activeView === 'library' ? '3px 3px 0 0 #1a1814' : 'none',
              }}
            >
              <Library size={15} />
              本地文献
            </button>
            <div style={{
              background: S.surface,
              border: `1.5px solid ${S.borderThin}`,
              borderRadius: 10,
              padding: 12,
              display: 'grid',
              gap: 10,
            }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                <span style={{ fontSize: 11, color: S.textSub, fontWeight: 800 }}>候选记录</span>
                <strong style={{ fontSize: 18, color: S.text }}>{collectionResults.length}</strong>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                <span style={{ fontSize: 11, color: S.textSub, fontWeight: 800 }}>子查询</span>
                <strong style={{ fontSize: 18, color: S.text }}>{collectionResponse?.queryMatrix.length ?? 0}</strong>
              </div>
            </div>
          </aside>
          )}

          <section style={{ minWidth: 0 }}>
            {!isCollectionView && (
            <div style={{
              background: S.surface,
              border: `2px solid ${S.border}`,
              borderRadius: 14,
              boxShadow: '3px 3px 0 0 #1a1814',
              padding: 18,
              marginBottom: 18,
            }}>
              <ReferenceSearchBar
                value={searchQuery}
                onChange={handleSearchQueryChange}
                onSearch={handleSearch}
                placeholder="输入关键词搜索文献内容..."
              />
            </div>
            )}

            {showCollection ? (
              collectionMutation.isPending || (collectionJobId && collectionStatus && collectionStatus.status !== 'completed' && collectionStatus.status !== 'failed') ? (
                <div style={{
                  background: S.surface,
                  border: `2px solid ${S.border}`,
                  borderRadius: 14,
                  boxShadow: '3px 3px 0 0 #1a1814',
                  padding: 32,
                  maxWidth: 520,
                  margin: '0 auto',
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 20 }}>
                    <Loader2 size={20} style={{ color: S.textMuted, animation: 'spin 0.8s linear infinite' }} />
                    <span style={{ fontSize: 15, fontWeight: 800, color: S.text }}>正在收集文献资料</span>
                  </div>
                  <div style={{
                    height: 8,
                    background: '#e8e6e1',
                    borderRadius: 4,
                    overflow: 'hidden',
                    marginBottom: 16,
                  }}>
                    <div style={{
                      height: '100%',
                      width: `${collectionStatus?.progress ?? 5}%`,
                      background: S.accent,
                      borderRadius: 4,
                      transition: 'width 0.4s ease',
                    }} />
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 20 }}>
                    <span style={{ fontSize: 12, color: S.textSub, fontWeight: 700 }}>
                      {collectionStatus?.phase === 'generating_queries' ? '正在生成查询...' : collectionStatus?.phase === 'searching' ? '正在搜索文献...' : '准备中...'}
                    </span>
                    <span style={{ fontSize: 12, color: S.textMuted, fontWeight: 700 }}>{collectionStatus?.progress ?? 0}%</span>
                  </div>
                  {collectionStatus?.queryProgress && collectionStatus.queryProgress.length > 0 && (
                    <div style={{ display: 'grid', gap: 8 }}>
                      {collectionStatus.queryProgress.map((qp: QueryProgressItem) => (
                        <div key={qp.id} style={{
                          display: 'flex', alignItems: 'center', gap: 10,
                          padding: '8px 12px',
                          background: qp.status === 'completed' ? '#f0fdf4' : qp.status === 'running' ? '#fefce8' : qp.status === 'failed' ? '#fef2f2' : '#fafaf9',
                          borderRadius: 8,
                          border: `1px solid ${qp.status === 'completed' ? '#bbf7d0' : qp.status === 'running' ? '#fef08a' : qp.status === 'failed' ? '#fecaca' : S.borderThin}`,
                        }}>
                          <span style={{ fontSize: 14 }}>
                            {qp.status === 'completed' ? '✅' : qp.status === 'running' ? '🔄' : qp.status === 'failed' ? '❌' : '⏳'}
                          </span>
                          <span style={{ fontSize: 12, fontWeight: 700, color: S.text, flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {qp.category}
                          </span>
                          <span style={{ fontSize: 11, color: S.textSub, fontWeight: 600 }}>
                            {qp.status === 'completed' ? '已完成' : qp.status === 'running' ? '搜索中...' : qp.status === 'failed' ? '失败' : '等待中'}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                  {pollErrorCount >= 3 && (
                    <div style={{ marginTop: 16, padding: '10px 14px', background: '#fef2f2', borderRadius: 8, border: '1px solid #fecaca' }}>
                      <p style={{ margin: 0, fontSize: 12, color: '#991b1b', fontWeight: 700 }}>网络异常，无法获取进度。请刷新页面重试。</p>
                    </div>
                  )}
                </div>
              ) : collectionStatus?.status === 'failed' ? (
                <div style={{
                  background: S.surface,
                  border: '2px solid #dc2626',
                  borderRadius: 14,
                  padding: 32,
                  textAlign: 'center',
                  maxWidth: 520,
                  margin: '0 auto',
                }}>
                  <p style={{ margin: 0, fontSize: 15, fontWeight: 800, color: '#dc2626' }}>文献收集失败</p>
                  <p style={{ margin: '8px 0 0', fontSize: 13, color: S.textSub }}>{collectionStatus.error || '未知错误'}</p>
                  <button
                    onClick={() => { setCollectionJobId(null); setCollectionStatus(null); collectionMutation.mutate(); }}
                    style={{
                      marginTop: 16, padding: '8px 16px', border: `2px solid ${S.border}`, borderRadius: 10,
                      background: S.surface, fontSize: 13, fontWeight: 800, cursor: 'pointer', boxShadow: '2px 2px 0 0 #1a1814',
                    }}
                  >
                    重试
                  </button>
                </div>
              ) : collectionResponse ? (
                <div style={{ display: 'grid', gap: 16 }}>
                  <div style={{
                    background: S.surface,
                    border: `2px solid ${S.border}`,
                    borderRadius: 14,
                    boxShadow: '3px 3px 0 0 #1a1814',
                    padding: 16,
                  }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, alignItems: 'flex-start', marginBottom: 12 }}>
                      <div>
                        <p style={{ margin: 0, fontSize: 16, fontWeight: 900 }}>联网收集结果</p>
                        <p style={{ margin: '5px 0 0', fontSize: 12, color: S.textSub, fontWeight: 700 }}>
                          {collectionResponse.dedupedCount} 条记录 · {collectionResponse.queryMatrix.length} 个子查询
                        </p>
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                        <span style={{
                          border: `1.5px solid ${S.border}`,
                          borderRadius: 999,
                          padding: '4px 9px',
                          fontSize: 11,
                          fontWeight: 900,
                          background: '#f1f7f4',
                          color: '#166534',
                          whiteSpace: 'nowrap',
                        }}>
                          PDF优先
                        </span>
                        <button
                          onClick={handleCollectReferences}
                          disabled={collectionMutation.isPending}
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: 6,
                            border: `1.5px solid ${S.border}`,
                            borderRadius: 8,
                            padding: '5px 10px',
                            fontSize: 11,
                            fontWeight: 900,
                            color: S.text,
                            background: S.surface,
                            cursor: collectionMutation.isPending ? 'wait' : 'pointer',
                          }}
                        >
                          <RefreshCw size={12} />
                          重新收集
                        </button>
                      </div>
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                      {collectionResponse.queryMatrix.map((query) => (
                        <span
                          key={query.id}
                          title={query.query}
                          style={{
                            border: `1px solid ${S.borderThin}`,
                            borderRadius: 999,
                            padding: '5px 9px',
                            fontSize: 11,
                            color: S.textSub,
                            background: '#fafaf9',
                            fontWeight: 800,
                            maxWidth: 260,
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {query.category}
                        </span>
                      ))}
                    </div>
                  </div>

                  {collectionResults.length === 0 ? (
                    <div style={{
                      background: S.surface,
                      border: `2px dashed ${S.borderThin}`,
                      borderRadius: 14,
                      padding: '54px 24px',
                      textAlign: 'center',
                    }}>
                      <p style={{ margin: 0, color: S.textSub, fontSize: 14 }}>未收集到候选文献</p>
                    </div>
                  ) : (
                    <div style={{ display: 'grid', gap: 14 }}>
                      {collectionResults.map((result) => (
                        <div
                          key={result.id}
                          className="ref-card"
                          style={{
                            background: S.surface,
                            border: `2px solid ${S.border}`,
                            borderRadius: 14,
                            boxShadow: '3px 3px 0 0 #1a1814',
                            overflow: 'hidden',
                          }}
                        >
                          <div style={{
                            padding: '16px 18px',
                            borderBottom: `1.5px solid ${S.borderThin}`,
                            display: 'flex',
                            alignItems: 'flex-start',
                            gap: 12,
                          }}>
                            <div style={{
                              width: 44,
                              height: 44,
                              flexShrink: 0,
                              background: result.isPdf ? '#ecfdf3' : S.bg,
                              border: `1.5px solid ${result.isPdf ? '#86efac' : S.borderThin}`,
                              borderRadius: 10,
                              display: 'flex',
                              alignItems: 'center',
                              justifyContent: 'center',
                              color: result.isPdf ? '#166534' : S.textSub,
                            }}>
                              <FileText size={20} />
                            </div>
                            <div style={{ flex: 1, minWidth: 0 }}>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 6 }}>
                                <span style={{
                                  border: `1px solid ${S.borderThin}`,
                                  borderRadius: 999,
                                  padding: '2px 8px',
                                  fontSize: 10,
                                  fontWeight: 900,
                                  color: result.isPdf ? '#166534' : S.textSub,
                                  background: result.isPdf ? '#ecfdf3' : '#fafaf9',
                                }}>
                                  {sourceTypeLabel[result.sourceType] ?? '资料'}
                                </span>
                                <span style={{ fontSize: 11, color: S.textMuted, fontWeight: 700 }}>{result.category}</span>
                              </div>
                              <p style={{
                                margin: 0,
                                fontSize: 15,
                                fontWeight: 850,
                                color: S.text,
                                lineHeight: 1.35,
                              }}>
                                {result.title}
                              </p>
                              <p style={{
                                margin: '7px 0 0',
                                fontSize: 12,
                                color: S.textSub,
                                fontWeight: 700,
                                overflow: 'hidden',
                                textOverflow: 'ellipsis',
                                whiteSpace: 'nowrap',
                              }}>
                                {result.siteName || '未知来源'} · {result.url}
                              </p>
                            </div>
                            <button
                              onClick={() => window.open(result.url, '_blank', 'noopener,noreferrer')}
                              style={{
                                width: 34,
                                height: 34,
                                flexShrink: 0,
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'center',
                                borderRadius: 8,
                                border: `1.5px solid ${S.borderThin}`,
                                background: S.surface,
                                color: S.text,
                                cursor: 'pointer',
                              }}
                              title="打开链接"
                            >
                              <ExternalLink size={15} />
                            </button>
                            <button
                              onClick={() => handleCopy(result.url, result.id)}
                              style={{
                                width: 34,
                                height: 34,
                                flexShrink: 0,
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'center',
                                borderRadius: 8,
                                border: `1.5px solid ${S.borderThin}`,
                                background: copiedId === result.id ? '#ecfdf3' : S.surface,
                                color: copiedId === result.id ? '#166534' : S.text,
                                cursor: 'pointer',
                                transition: 'all 0.15s',
                              }}
                              title="复制链接"
                            >
                              {copiedId === result.id ? <Check size={15} /> : <Copy size={15} />}
                            </button>
                          </div>
                          <div style={{
                            padding: '11px 18px',
                            background: '#fafaf9',
                            display: 'flex',
                            gap: 8,
                            alignItems: 'center',
                          }}>
                            <Search size={13} style={{ color: S.textMuted, flexShrink: 0 }} />
                            <span style={{
                              fontSize: 11,
                              color: S.textSub,
                              fontWeight: 700,
                              overflow: 'hidden',
                              textOverflow: 'ellipsis',
                              whiteSpace: 'nowrap',
                            }}>
                              {result.query}
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ) : (
                <div style={{
                  background: S.surface,
                  border: `2px dashed ${S.borderThin}`,
                  borderRadius: 14,
                  padding: '54px 24px',
                  textAlign: 'center',
                }}>
                  <p style={{ margin: 0, color: S.textSub, fontSize: 14 }}>暂无收集结果</p>
                  <button
                    onClick={handleCollectReferences}
                    disabled={collectionMutation.isPending}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                      marginTop: 14,
                      border: `1.5px solid ${S.border}`,
                      borderRadius: 8,
                      padding: '7px 12px',
                      fontSize: 12,
                      fontWeight: 900,
                      color: S.text,
                      background: S.surface,
                      cursor: collectionMutation.isPending ? 'wait' : 'pointer',
                      boxShadow: '2px 2px 0 0 #1a1814',
                    }}
                  >
                    <RefreshCw size={13} />
                    重新收集
                  </button>
                </div>
              )
            ) : isSearching ? (
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '86px 0' }}>
                <Loader2 size={22} style={{ color: S.textMuted, animation: 'spin 0.8s linear infinite' }} />
              </div>
            ) : showSearch ? (
              <div>
                <p style={{ fontSize: 13, color: S.textSub, marginBottom: 12, fontWeight: 600 }}>
                  检索"{activeSearch}"匹配到 {searchResults.length} 条证据
                </p>
                {searchResults.length === 0 ? (
                  <div style={{
                    background: S.surface,
                    border: `2px dashed ${S.borderThin}`,
                    borderRadius: 14,
                    padding: '54px 24px',
                    textAlign: 'center',
                  }}>
                    <p style={{ margin: 0, color: S.textSub, fontSize: 14 }}>未找到相关内容</p>
                  </div>
                ) : (
                  <div style={{ display: 'grid', gap: 14 }}>
                    {searchResults.map((result) => (
                      <EvidenceCard
                        key={result.evidenceId}
                        evidence={result}
                        copied={copiedId === result.evidenceId}
                        className="ref-card border-2 border-stone-900 shadow-[3px_3px_0_0_#1a1814]"
                        onCopy={(text) => handleCopy(text, result.evidenceId)}
                      />
                    ))}
                  </div>
                )}
              </div>
            ) : isLoading ? (
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '86px 0' }}>
                <Loader2 size={22} style={{ color: S.textMuted, animation: 'spin 0.8s linear infinite' }} />
              </div>
            ) : references.length === 0 ? (
              <div style={{
                background: S.surface,
                border: `2.5px dashed #c4bfb4`,
                borderRadius: 16,
                minHeight: 260,
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 10,
              }}>
                <FileText size={28} style={{ color: S.textMuted }} />
                <p style={{ margin: 0, color: S.text, fontSize: 18, fontWeight: 800 }}>暂无参考文献</p>
                <p style={{ margin: 0, color: S.textSub, fontSize: 13 }}>支持 PDF、Word (.docx)、文本文件</p>
              </div>
            ) : (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))', gap: 16 }}>
                {references.map((ref) => {
                  const getFileIcon = (type: string) => {
                    if (type.includes('pdf')) return '📄';
                    if (type.includes('word') || type.includes('docx')) return '📝';
                    return '📃';
                  };

                  return (
                    <div
                      key={ref.id}
                      className="ref-card"
                      style={{
                        background: S.surface,
                        border: `2px solid ${S.border}`,
                        borderRadius: 14,
                        boxShadow: '3px 3px 0 0 #1a1814',
                        overflow: 'hidden',
                        display: 'flex',
                        flexDirection: 'column',
                      }}
                    >
                      <div style={{
                        padding: '16px 18px',
                        borderBottom: `1.5px solid ${S.borderThin}`,
                        display: 'flex',
                        alignItems: 'flex-start',
                        gap: 12,
                      }}>
                        <div style={{
                          width: 44,
                          height: 44,
                          flexShrink: 0,
                          background: S.bg,
                          border: `1.5px solid ${S.borderThin}`,
                          borderRadius: 10,
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          fontSize: 20,
                        }}>
                          {getFileIcon(ref.fileType)}
                        </div>
                        <div style={{ flex: 1, minWidth: 0 }}>
                          <p style={{
                            margin: 0,
                            fontSize: 15,
                            fontWeight: 800,
                            color: S.text,
                            lineHeight: 1.3,
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            display: '-webkit-box',
                            WebkitLineClamp: 2,
                            WebkitBoxOrient: 'vertical',
                          }}>
                            {ref.filename}
                          </p>
                          <p style={{
                            margin: '6px 0 0',
                            fontSize: 11,
                            color: S.textMuted,
                            fontWeight: 600,
                          }}>
                            {ref.fileType.toUpperCase()}
                          </p>
                          <ReferenceStatusBadges
                            ragStatus={ref.ragStatus}
                            ragError={ref.ragError}
                            chunkCount={ref.chunkCount}
                            pageIndexStatus={ref.pageIndexStatus}
                            pageIndexError={ref.pageIndexError}
                            sectionCount={ref.sectionCount}
                            pageCount={ref.pageCount}
                          />
                        </div>
                      </div>
                      <div style={{
                        padding: '12px 18px',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 10,
                        background: '#fafaf9',
                      }}>
                        <span style={{
                          fontSize: 11,
                          color: S.textSub,
                          fontWeight: 600,
                        }}>
                          {new Date(ref.createdAt).toLocaleDateString('zh-CN', {
                            year: 'numeric',
                            month: '2-digit',
                            day: '2-digit',
                          })}
                        </span>
                        <button
                          onClick={() => {
                            if (window.confirm(`确定要删除文献「${ref.filename}」吗？此操作不可撤销。`)) {
                              deleteMutation.mutate(ref.id);
                            }
                          }}
                          disabled={deleteMutation.isPending}
                          style={{
                            width: 32,
                            height: 32,
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            borderRadius: 8,
                            border: '1.5px solid #fecaca',
                            background: '#fff5f5',
                            color: '#dc2626',
                            cursor: deleteMutation.isPending ? 'not-allowed' : 'pointer',
                            opacity: deleteMutation.isPending ? 0.6 : 1,
                            transition: 'all 0.15s',
                          }}
                          onMouseEnter={(e) => {
                            if (!deleteMutation.isPending) {
                              e.currentTarget.style.transform = 'scale(1.08)';
                              e.currentTarget.style.borderColor = '#dc2626';
                            }
                          }}
                          onMouseLeave={(e) => {
                            e.currentTarget.style.transform = '';
                            e.currentTarget.style.borderColor = '#fecaca';
                          }}
                        >
                          <Trash2 size={14} />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      </main>

      <footer style={{ background: S.footerBg, borderTop: `2px solid ${S.border}`, padding: '18px 40px' }}>
        <div style={{ maxWidth: 1160, margin: '0 auto', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <span style={{ fontSize: 12, color: '#ffffff88', fontWeight: 700 }}>TextWeaver · 灵思睿著</span>
          <span style={{ fontSize: 12, color: '#ffffff55' }}>© 2026 技术支持：鵬雲圖</span>
        </div>
      </footer>
    </div>
  );
}


// ===== File: frontend/src/pages/register.tsx =====
import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { useAuthStore } from '@/store/auth'
import * as authApi from '@/lib/auth-api'

const colors = {
  bg: '#f7f6f3',
  dark: '#1a1814',
  surface: '#ffffff',
  border: '#1a1814',
  borderThin: '#e2e0db',
  textSub: '#6b6860',
  textMuted: '#a8a49e',
  accent: '#fbbf24',
}

export default function RegisterPage() {
  const navigate = useNavigate()
  const phoneRegister = useAuthStore((s) => s.phoneRegister)
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  const [referralCode, setReferralCode] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [sendingCode, setSendingCode] = useState(false)
  const [countdown, setCountdown] = useState(0)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      await phoneRegister(phone, code, referralCode)
      navigate('/', { replace: true })
    } catch (err: unknown) {
      const e2 = err as { response?: { data?: { error?: string } } }
      setError(e2?.response?.data?.error ?? '注册失败，请检查手机号、验证码和推荐码')
    } finally {
      setLoading(false)
    }
  }

  const handleSendCode = async () => {
    if (!phone) {
      setError('请输入手机号')
      return
    }
    setError('')
    setSendingCode(true)
    try {
      const res = await authApi.sendSmsCode(phone, 'register')
      if (res.dryRunCode) {
        setCode(res.dryRunCode)
      }
      setCountdown(60)
      const timer = window.setInterval(() => {
        setCountdown((value) => {
          if (value <= 1) {
            window.clearInterval(timer)
            return 0
          }
          return value - 1
        })
      }, 1000)
    } catch (err: unknown) {
      const e2 = err as { response?: { data?: { error?: string } } }
      setError(e2?.response?.data?.error ?? '验证码发送失败')
    } finally {
      setSendingCode(false)
    }
  }

  const inputStyle = {
    width: '100%', padding: '10px 12px', fontSize: '14px',
    border: `1.5px solid ${colors.borderThin}`, background: colors.bg,
    color: colors.dark, outline: 'none', boxSizing: 'border-box' as const,
    transition: 'border-color 0.15s',
  }

  return (
    <div style={{
      minHeight: '100vh',
      display: 'flex',
      fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
      background: colors.bg,
    }}>
      {/* Left brand panel */}
      <div style={{
        width: '45%',
        background: colors.dark,
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        padding: '48px',
        position: 'relative',
        overflow: 'hidden',
      }}>
        <div style={{
          position: 'absolute', inset: 0, opacity: 0.08,
          backgroundImage: 'radial-gradient(circle, #ffffff 1px, transparent 1px)',
          backgroundSize: '24px 24px',
        }} />
        <div style={{ position: 'relative', zIndex: 1 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '64px' }}>
            <div style={{
              width: 36, height: 36,
              background: colors.accent,
              border: `2px solid ${colors.accent}`,
              display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '3px', padding: '6px',
            }}>
              {[0,1,2,3].map(i => (
                <div key={i} style={{ background: colors.dark, borderRadius: '1px' }} />
              ))}
            </div>
            <div>
              <div style={{ color: '#ffffff', fontWeight: 800, fontSize: '16px', letterSpacing: '-0.5px', lineHeight: 1.2 }}>
                TextWeaver
              </div>
              <div style={{ color: colors.textMuted, fontWeight: 600, fontSize: '12px', letterSpacing: '0.5px' }}>
                灵思睿著
              </div>
            </div>
          </div>
          <div>
            <h1 style={{
              color: '#ffffff', fontWeight: 900, fontSize: '36px',
              lineHeight: 1.15, letterSpacing: '-1.5px', marginBottom: '16px',
            }}>
              开始您的<br />创作之旅
            </h1>
            <p style={{ color: colors.textMuted, fontSize: '15px', lineHeight: 1.6, maxWidth: '280px' }}>
              加入 TextWeaver，体验 AI 驱动的智能内容创作平台。
            </p>
          </div>
        </div>
        <div style={{ position: 'relative', zIndex: 1 }}>
          {[
            { dot: '#fbbf24', text: '邀请制注册，保障平台质量' },
            { dot: '#60a5fa', text: '无限项目空间，自由创作' },
            { dot: '#fb7185', text: '专业 AI 模型，精准生成内容' },
          ].map(({ dot, text }) => (
            <div key={text} style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '16px' }}>
              <div style={{ width: 8, height: 8, borderRadius: '50%', background: dot, flexShrink: 0 }} />
              <span style={{ color: '#d1cfc9', fontSize: '14px' }}>{text}</span>
            </div>
          ))}
          <p style={{ color: colors.textMuted, fontSize: '12px', marginTop: '32px' }}>
            © 2026 鵬雲圖. All rights reserved.
          </p>
        </div>
      </div>

      {/* Right form panel */}
      <div style={{
        flex: 1,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '48px',
        background: colors.bg,
      }}>
        <div style={{ width: '100%', maxWidth: '400px' }}>
          <div style={{ marginBottom: '40px' }}>
            <h2 style={{
              fontWeight: 900, fontSize: '28px', color: colors.dark,
              letterSpacing: '-1px', marginBottom: '8px',
            }}>
              创建账号
            </h2>
            <p style={{ color: colors.textSub, fontSize: '14px' }}>
              填写手机号、验证码和推荐码完成注册
            </p>
          </div>

          <div style={{
            background: colors.surface,
            border: `2px solid ${colors.border}`,
            boxShadow: '6px 6px 0 0 #1a1814',
            padding: '32px',
          }}>
            <form onSubmit={handleSubmit}>
              <div style={{ marginBottom: '20px' }}>
                <label style={{
                  display: 'block', fontWeight: 700, fontSize: '13px',
                  color: colors.dark, marginBottom: '8px', letterSpacing: '0.3px',
                }}>
                  手机号
                </label>
                <input
                  type="tel"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  required
                  autoComplete="tel"
                  placeholder="请输入手机号"
                  style={inputStyle}
                  onFocus={(e) => { e.target.style.borderColor = colors.dark; e.target.style.boxShadow = `2px 2px 0 0 ${colors.dark}` }}
                  onBlur={(e) => { e.target.style.borderColor = colors.borderThin; e.target.style.boxShadow = 'none' }}
                />
              </div>

              <div style={{ marginBottom: '20px' }}>
                <label style={{
                  display: 'block', fontWeight: 700, fontSize: '13px',
                  color: colors.dark, marginBottom: '8px', letterSpacing: '0.3px',
                }}>
                  验证码
                </label>
                <div style={{ display: 'flex', gap: 8 }}>
                  <input
                    type="text"
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    required
                    inputMode="numeric"
                    maxLength={6}
                    autoComplete="one-time-code"
                    placeholder="6位验证码"
                    style={{ ...inputStyle, flex: 1, minWidth: 0 }}
                    onFocus={(e) => { e.target.style.borderColor = colors.dark; e.target.style.boxShadow = `2px 2px 0 0 ${colors.dark}` }}
                    onBlur={(e) => { e.target.style.borderColor = colors.borderThin; e.target.style.boxShadow = 'none' }}
                  />
                  <button
                    type="button"
                    onClick={handleSendCode}
                    disabled={sendingCode || countdown > 0}
                    style={{
                      width: 112, padding: '10px 8px', fontSize: 13, fontWeight: 700,
                      background: countdown > 0 || sendingCode ? colors.borderThin : colors.accent,
                      color: colors.dark, border: `1.5px solid ${colors.border}`,
                      cursor: countdown > 0 || sendingCode ? 'not-allowed' : 'pointer',
                    }}
                  >
                    {countdown > 0 ? `${countdown}s` : sendingCode ? '发送中' : '发送验证码'}
                  </button>
                </div>
              </div>

              <div style={{ marginBottom: '24px' }}>
                <label style={{
                  display: 'block', fontWeight: 700, fontSize: '13px',
                  color: colors.dark, marginBottom: '8px', letterSpacing: '0.3px',
                }}>
                  推荐码
                </label>
                <input
                  type="text"
                  value={referralCode}
                  onChange={(e) => setReferralCode(e.target.value)}
                  required
                  placeholder="请输入邀请推荐码"
                  style={inputStyle}
                  onFocus={(e) => { e.target.style.borderColor = colors.dark; e.target.style.boxShadow = `2px 2px 0 0 ${colors.dark}` }}
                  onBlur={(e) => { e.target.style.borderColor = colors.borderThin; e.target.style.boxShadow = 'none' }}
                />
              </div>

              {error && (
                <div style={{
                  background: '#fef2f2', border: `1.5px solid #fca5a5`,
                  padding: '10px 12px', marginBottom: '20px', fontSize: '13px', color: '#dc2626',
                }}>
                  {error}
                </div>
              )}

              <button
                type="submit"
                disabled={loading}
                style={{
                  width: '100%', padding: '12px', fontWeight: 800, fontSize: '14px',
                  background: loading ? colors.textMuted : colors.dark,
                  color: '#ffffff', border: `2px solid ${colors.dark}`,
                  boxShadow: loading ? 'none' : '3px 3px 0 0 #fbbf24',
                  cursor: loading ? 'not-allowed' : 'pointer',
                  letterSpacing: '0.5px', transition: 'all 0.1s',
                }}
                onMouseEnter={(e) => { if (!loading) { (e.target as HTMLButtonElement).style.transform = 'translate(-1px, -1px)'; (e.target as HTMLButtonElement).style.boxShadow = '4px 4px 0 0 #fbbf24' } }}
                onMouseLeave={(e) => { (e.target as HTMLButtonElement).style.transform = 'none'; (e.target as HTMLButtonElement).style.boxShadow = loading ? 'none' : '3px 3px 0 0 #fbbf24' }}
              >
                {loading ? '注册中...' : '手机号注册'}
              </button>
            </form>
          </div>

          <p style={{ textAlign: 'center', marginTop: '24px', fontSize: '14px', color: colors.textSub }}>
            已有账号？{' '}
            <Link to="/login" style={{ color: colors.dark, fontWeight: 700, textDecoration: 'none', borderBottom: `2px solid ${colors.accent}` }}>
              立即登录
            </Link>
          </p>
        </div>
      </div>
    </div>
  )
}


// ===== File: frontend/src/store/auth.ts =====
import { create } from 'zustand';
import type { AuthUser } from '@/types/auth';
import * as authApi from '@/lib/auth-api';

const TOKEN_KEY = 'textweaver_auth_token';

interface AuthState {
  token: string | null;
  user: AuthUser | null;
  isInitializing: boolean;

  register: (email: string, password: string, referralCode: string) => Promise<void>;
  login: (username: string, password: string) => Promise<void>;
  phoneRegister: (phone: string, code: string, referralCode: string) => Promise<void>;
  phoneLogin: (phone: string, code: string) => Promise<void>;
  logout: () => void;
  initAuth: () => Promise<void>;
  updateUser: (user: AuthUser) => void;
}

export const useAuthStore = create<AuthState>((set) => ({
  token: null,
  user: null,
  isInitializing: true,

  register: async (email, password, referralCode) => {
    const { token, user } = await authApi.register(email, password, referralCode);
    localStorage.setItem(TOKEN_KEY, token);
    set({ token, user });
  },

  login: async (username, password) => {
    const { token, user } = await authApi.login(username, password);
    localStorage.setItem(TOKEN_KEY, token);
    set({ token, user });
  },

  phoneRegister: async (phone, code, referralCode) => {
    const { token, user } = await authApi.phoneRegister(phone, code, referralCode);
    localStorage.setItem(TOKEN_KEY, token);
    set({ token, user });
  },

  phoneLogin: async (phone, code) => {
    const { token, user } = await authApi.phoneLogin(phone, code);
    localStorage.setItem(TOKEN_KEY, token);
    set({ token, user });
  },

  logout: () => {
    localStorage.removeItem(TOKEN_KEY);
    set({ token: null, user: null });
  },

  initAuth: async () => {
    const token = localStorage.getItem(TOKEN_KEY);
    if (!token) {
      set({ isInitializing: false });
      return;
    }

    try {
      const user = await authApi.getCurrentUser();
      set({ token, user, isInitializing: false });
    } catch {
      localStorage.removeItem(TOKEN_KEY);
      set({ token: null, user: null, isInitializing: false });
    }
  },

  updateUser: (user) => set({ user }),
}));


// ===== File: frontend/src/store/canvas.ts =====
import { create } from 'zustand';

export interface CanvasStore {
  // 全局 UI 状态（仅保留）
  selectedNodeId: string | null;
  displayMode: 'compact' | 'detailed' | 'preview';

  // 状态操作
  setSelectedNodeId: (id: string | null) => void;
  setDisplayMode: (mode: 'compact' | 'detailed' | 'preview') => void;
}

export const useCanvasStore = create<CanvasStore>((set) => ({
  selectedNodeId: null,
  displayMode: 'detailed',
  setSelectedNodeId: (id) => set({ selectedNodeId: id }),
  setDisplayMode: (mode) => set({ displayMode: mode }),
}));


// ===== File: frontend/src/store/outline-editor.ts =====
import { create } from 'zustand';
import type { OutlineNode } from '@/types/outline';

type OutlineEditorState = {
  outline: OutlineNode[];
  directoryLevels: number[];
  contentTemplate: string;
  contentTemplateNodeId: string | null;
  setOutline: (outline: OutlineNode[]) => void;
  setDirectoryLevels: (levels: number[]) => void;
  setContentTemplate: (template: string) => void;
  setContentTemplateNodeId: (nodeId: string | null) => void;
  updateNode: (id: string, updates: Partial<OutlineNode>) => void;
  deleteNode: (id: string) => void;
  addNode: (parentId: string | null, node: Omit<OutlineNode, 'id' | 'children'>) => void;
  reset: () => void;
};

const generateId = () => Math.random().toString(36).substring(2, 11);

const updateNodeRecursive = (
  nodes: OutlineNode[],
  id: string,
  updates: Partial<OutlineNode>
): OutlineNode[] => {
  return nodes.map((node) => {
    if (node.id === id) {
      return { ...node, ...updates };
    }
    if (node.children.length > 0) {
      return {
        ...node,
        children: updateNodeRecursive(node.children, id, updates),
      };
    }
    return node;
  });
};

const deleteNodeRecursive = (nodes: OutlineNode[], id: string): OutlineNode[] => {
  return nodes
    .filter((node) => node.id !== id)
    .map((node) => ({
      ...node,
      children: deleteNodeRecursive(node.children, id),
    }));
};

const addNodeRecursive = (
  nodes: OutlineNode[],
  parentId: string | null,
  newNode: OutlineNode
): OutlineNode[] => {
  if (parentId === null) {
    return [...nodes, newNode];
  }

  return nodes.map((node) => {
    if (node.id === parentId) {
      return {
        ...node,
        children: [...node.children, newNode],
      };
    }
    if (node.children.length > 0) {
      return {
        ...node,
        children: addNodeRecursive(node.children, parentId, newNode),
      };
    }
    return node;
  });
};

export const useOutlineEditorStore = create<OutlineEditorState>((set) => ({
  outline: [],
  directoryLevels: [1, 2],
  contentTemplate: '',
  contentTemplateNodeId: null,
  setOutline: (outline) => set({ outline }),
  setDirectoryLevels: (levels) => set({ directoryLevels: levels }),
  setContentTemplate: (template) => set({ contentTemplate: template }),
  setContentTemplateNodeId: (nodeId) => set({ contentTemplateNodeId: nodeId }),
  updateNode: (id, updates) =>
    set((state) => ({
      outline: updateNodeRecursive(state.outline, id, updates),
    })),
  deleteNode: (id) =>
    set((state) => ({
      outline: deleteNodeRecursive(state.outline, id),
      contentTemplateNodeId: state.contentTemplateNodeId === id ? null : state.contentTemplateNodeId,
    })),
  addNode: (parentId, node) =>
    set((state) => ({
      outline: addNodeRecursive(state.outline, parentId, {
        ...node,
        id: generateId(),
        children: [],
      }),
    })),
  reset: () => set({ outline: [], directoryLevels: [1, 2], contentTemplate: '', contentTemplateNodeId: null }),
}));


// ===== File: frontend/src/store/project-editor.ts =====
import { create } from 'zustand';

interface ProjectEditorState {
  // 当前选中的节点ID
  selectedNodeId: string | null;
  setSelectedNodeId: (id: string | null) => void;

  // 配置抽屉状态
  isDrawerOpen: boolean;
  setDrawerOpen: (open: boolean) => void;

  // 配置抽屉当前激活的标签页
  activeDrawerTab: 'style' | 'outline' | 'directory' | 'template' | 'toc';
  setActiveDrawerTab: (tab: 'style' | 'outline' | 'directory' | 'template' | 'toc') => void;

  // 多选节点
  selectedNodeIds: Set<string>;
  toggleNodeSelection: (nodeId: string) => void;
  clearNodeSelection: () => void;

  // 正在生成内容的节点集合
  streamingNodeIds: Set<string>;
  addStreamingNode: (id: string) => void;
  removeStreamingNode: (id: string) => void;
}

export const useProjectEditorStore = create<ProjectEditorState>((set) => ({
  selectedNodeId: null,
  setSelectedNodeId: (id) => set({ selectedNodeId: id }),

  isDrawerOpen: false,
  setDrawerOpen: (open) => set({ isDrawerOpen: open }),

  activeDrawerTab: 'toc',
  setActiveDrawerTab: (tab) => set({ activeDrawerTab: tab }),

  selectedNodeIds: new Set(),
  toggleNodeSelection: (nodeId) =>
    set((state) => {
      const newSelection = new Set(state.selectedNodeIds);
      if (newSelection.has(nodeId)) {
        newSelection.delete(nodeId);
      } else {
        newSelection.add(nodeId);
      }
      return { selectedNodeIds: newSelection };
    }),
  clearNodeSelection: () => set({ selectedNodeIds: new Set() }),

  streamingNodeIds: new Set(),
  addStreamingNode: (id) =>
    set((state) => {
      const next = new Set(state.streamingNodeIds);
      next.add(id);
      return { streamingNodeIds: next };
    }),
  removeStreamingNode: (id) =>
    set((state) => {
      const next = new Set(state.streamingNodeIds);
      next.delete(id);
      return { streamingNodeIds: next };
    }),
}));


// ===== File: frontend/src/types/auth.ts =====
export interface AuthUser {
  id: string;
  email?: string | null;
  referralCode: string;
  nickname?: string | null;
  phone?: string | null;
  balance?: number;
  createdAt: string;
}

export interface LoginResponse {
  token: string;
  user: AuthUser;
}

export interface RegisterResponse {
  token: string;
  user: AuthUser;
}

export interface SendSmsResponse {
  message: string;
  dryRunCode?: string;
}

export type SmsPurpose = 'login' | 'register';


// ===== File: frontend/src/types/outline.ts =====
export type OutlineNode = {
  id: string;
  title: string;
  level: number;
  children: OutlineNode[];
};

export type TemplateNode = {
  title: string;
  level: number;
  children: TemplateNode[];
};

export type Project = {
  id: string;
  name: string;
  description?: string;
  subject?: string;
  gradeLevel?: string;
  targetAudience?: string;
  style?: string;
  styleTemplate?: object;
  contentTemplate?: string;
  tocTemplateTree?: TemplateNode[];
  directoryLevels?: number[];
  outline?: OutlineNode[];
  contentTemplateNodeId?: string;
  createdAt: string;
  updatedAt: string;
};

export type TocNode = {
  id: string;
  projectId: string;
  title: string;
  level: number;
  order: number;
  parentId?: string;
  styleTemplate?: string;
  createdAt: string;
  updatedAt: string;
};


```

---

## 附：源代码统计

| 指标 | 数值 |
| --- | --- |
| 总行数（拼接后） | 24397 |
| 前 30 页行数 | 1500 |
| 后 30 页行数 | 1500 |
| 抽取比例 | 12.3% |
| 涉及源文件数 | backend/src + frontend/src 合计 186 个（已排除 __tests__、generated、env.d.ts） |

## 附：源代码主要文件清单（用于核对原创性）

### 后端（backend/src）

| 模块 | 主要文件 | 职责 |
| --- | --- | --- |
| 应用入口 | `app.ts`, `server.ts` | Express 应用装配、HTTP 服务启动 |
| 认证 | `lib/auth.ts`, `middleware/auth.ts`, `routes/auth.ts` | JWT 鉴权、用户注册登录、邀请码 |
| 数据库 | `lib/prisma.ts`, `prisma/schema.prisma` | Prisma 客户端、数据模型 |
| AI 能力 | `lib/dashscope-embedding.ts`, `lib/dashscope-rewrite.ts`, `routes/ai-draft.ts`, `routes/style-recognition.ts` | 文本向量、AI 改稿、流式生成、体例识别 |
| RAG 检索 | `routes/references.ts` | 文献上传、切分、向量化、混合检索 |
| 业务路由 | `routes/projects.ts`, `routes/nodes.ts`, `routes/export.ts` | 项目、节点、Word/Markdown 导出 |
| 短信 | `lib/aliyun-sms.ts`, `lib/sms-*.ts` | 阿里云短信、验证码 |

### 前端（frontend/src）

| 模块 | 主要文件 | 职责 |
| --- | --- | --- |
| 页面 | `pages/project-editor.tsx`, `pages/canvas.tsx`, `pages/document-view.tsx` | 编辑器、画布、文稿视图 |
| 画布 | `components/canvas/*` | React Flow 节点、边、交互 |
| 编辑器 | `components/editor/*`, TipTap 扩展 | 富文本、Mermaid、KaTeX、代码高亮 |
| 参考文献 | `components/references/*` | 上传、检索、证据面板 |
| 状态管理 | `stores/*`, `hooks/*` | Zustand、TanStack Query |
| UI 基础 | `components/ui/*` | shadcn/ui 组件库 |
