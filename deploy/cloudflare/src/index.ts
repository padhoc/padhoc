// Padhoc on Cloudflare: a Worker in front of one container. The container runs the image built
// from the repository's Dockerfile, with the API, console, MCP server and job worker in one
// process (PADHOC_RUN_WORKER). One Durable Object owns the container and every request goes to
// it; a cron trigger keeps it running between requests, so scheduled jobs run too.
import { DurableObject } from "cloudflare:workers";

const PORT = 8000;
const NAME = "padhoc";
// Half a vCPU (billed only while busy), 1.5 GiB of memory, and disk for the 0.8 GB image.
const INSTANCE = { vcpu: 0.5, memoryMib: 1536, diskMb: 4000 };
// The longest the platform allows; the cron trigger renews it every minute.
const INACTIVITY_TIMEOUT_MS = 6 * 60 * 60 * 1000;
// A first start runs the migrations before the server listens.
const READY_TIMEOUT_MS = 3 * 60 * 1000;
// A restart for a new image or new settings lets running jobs finish for this long.
const STOP_GRACE_MS = 30 * 1000;
const REQUIRED = ["PADHOC_DATABASE_URL", "PADHOC_MASTER_KEY"];

// PADHOC_BASE_URL is optional, so `wrangler types` does not list it.
type PadhocEnv = Env & { PADHOC_BASE_URL?: string };
// What the running container was started with: its image and a digest of its settings.
type Started = { image: string; settings: string };

export class Padhoc extends DurableObject<PadhocEnv> {
	private starting: Promise<void> | undefined;
	private monitoring: Promise<void> | undefined;
	private ready = false;
	private origin: string | undefined;

	constructor(ctx: DurableObjectState, env: PadhocEnv) {
		super(ctx, env);
		const container = ctx.container;
		if (container?.running) {
			// The Durable Object restarted while the container kept running.
			this.ready = true;
			void ctx.blockConcurrencyWhile(() => container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS));
			this.observeExit();
		}
	}

	async fetch(request: Request): Promise<Response> {
		const missing = REQUIRED.filter((name) => !(this.env as unknown as Record<string, unknown>)[name]);
		if (missing.length > 0) {
			return text(500, `Padhoc needs these secrets before it can start: ${missing.join(", ")}.`);
		}
		const url = new URL(request.url);
		await this.rememberOrigin(url.origin);
		try {
			await this.ensureRunning();
		} catch (error) {
			console.error("Padhoc did not start:", error);
			return text(503, "Padhoc is starting or could not start. Retry in a minute, or read the container logs.");
		}
		// Same host and path, plain HTTP to the container; uvicorn trusts X-Forwarded-Proto.
		url.protocol = "http:";
		const forwarded = new Request(url, request);
		forwarded.headers.set("x-forwarded-proto", "https");
		return this.ctx.container!.getTcpPort(PORT).fetch(forwarded);
	}

	/** Start the container unless it is running with the current image and settings. The cron
	 * trigger calls this every minute; before the first visit there is no address yet, so it
	 * waits for that visit. */
	async ensureRunning(): Promise<void> {
		this.starting ??= this.startIfNeeded().finally(() => {
			this.starting = undefined;
		});
		await this.starting;
	}

	private async startIfNeeded(): Promise<void> {
		const container = this.ctx.container!;
		const baseUrl = await this.baseUrl();
		if (!baseUrl) return;
		const env = this.containerEnv(baseUrl);
		// A deploy does not restart a running container, so compare what it was started with.
		const wanted: Started = { image: container.images.app, settings: await digest(env) };
		const started = await this.ctx.storage.get<Started>("started");
		const changed = !started || started.image !== wanted.image || started.settings !== wanted.settings;

		// A container without a record was started before this code: adopt it as it is.
		if (container.running && started && changed) {
			console.log("New image or settings: restarting the container");
			await this.stop();
		}
		if (!container.running) {
			this.ready = false;
			container.start({ image: wanted.image, instance: INSTANCE, enableInternet: true, env });
		}
		if (changed) await this.ctx.storage.put("started", wanted);
		this.observeExit();
		await container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS);
		if (!this.ready) await this.waitUntilListening();
	}

	private async stop(): Promise<void> {
		const container = this.ctx.container!;
		container.signal(15);
		await Promise.race([this.monitoring, scheduler.wait(STOP_GRACE_MS)]);
		if (container.running) await container.destroy();
		this.ready = false;
	}

	private async waitUntilListening(): Promise<void> {
		const port = this.ctx.container!.getTcpPort(PORT);
		const deadline = Date.now() + READY_TIMEOUT_MS;
		while (Date.now() < deadline) {
			try {
				const response = await port.fetch("http://container/healthz", { signal: AbortSignal.timeout(2000) });
				await response.body?.cancel();
				if (response.ok) {
					this.ready = true;
					return;
				}
			} catch {
				// Not listening yet.
			}
			await scheduler.wait(500);
		}
		throw new Error(`the container did not answer on port ${PORT}`);
	}

	private observeExit(): void {
		if (this.monitoring) return;
		this.monitoring = this.ctx
			.container!.monitor()
			.then(() => console.log("The container stopped"))
			.catch((error: unknown) => console.error("The container failed:", error))
			.finally(() => {
				this.monitoring = undefined;
				this.ready = false;
			});
		this.ctx.waitUntil(this.monitoring);
	}

	/** Every PADHOC_* variable and secret, plus the public address. */
	private containerEnv(baseUrl: string): Record<string, string> {
		const env: Record<string, string> = {};
		for (const [key, value] of Object.entries(this.env)) {
			if (key.startsWith("PADHOC_") && typeof value === "string") env[key] = value;
		}
		env.PADHOC_BASE_URL = baseUrl;
		return env;
	}

	/** PADHOC_BASE_URL when set; otherwise the address of the first visit (workers.dev). */
	private async baseUrl(): Promise<string | undefined> {
		if (this.env.PADHOC_BASE_URL) return this.env.PADHOC_BASE_URL.replace(/\/$/, "");
		this.origin ??= await this.ctx.storage.get<string>("origin");
		return this.origin;
	}

	private async rememberOrigin(origin: string): Promise<void> {
		if (await this.baseUrl()) return;
		this.origin = origin;
		await this.ctx.storage.put("origin", origin);
	}
}

function text(status: number, body: string): Response {
	return new Response(`${body}\n`, { status, headers: { "content-type": "text/plain; charset=utf-8", "retry-after": "30" } });
}

async function digest(values: Record<string, string>): Promise<string> {
	const sorted = JSON.stringify(Object.entries(values).sort(([a], [b]) => a.localeCompare(b)));
	const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(sorted));
	return [...new Uint8Array(hash).slice(0, 8)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function padhoc(env: Env): DurableObjectStub<Padhoc> {
	return env.PADHOC.getByName(NAME);
}

export default {
	async fetch(request, env): Promise<Response> {
		return padhoc(env).fetch(request);
	},
	async scheduled(_controller, env, ctx): Promise<void> {
		ctx.waitUntil(padhoc(env).ensureRunning());
	},
} satisfies ExportedHandler<Env>;
