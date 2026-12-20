import type { Provider } from "./payments.ts";

export interface Service {
  execute(line: string): Promise<string>;
}

export function createService(provider: Provider): Service {
  return {
    async execute(line: string): Promise<string> {
      throw new Error("not written yet");
    },
  };
}
