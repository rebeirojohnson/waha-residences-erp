import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider, MutationCache } from "@tanstack/react-query";
import { ApiError } from './api';
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import "./styles.css";

const queryClient = new QueryClient({
  mutationCache:new MutationCache({onError(error){
    if(error instanceof ApiError && [403,404,409].includes(error.status)) void queryClient.invalidateQueries();
  }}),
  defaultOptions: {
    queries: { staleTime: 0, gcTime:0, refetchOnWindowFocus: true, retry: (n,error)=>n<1 && (!(error instanceof ApiError)||error.status>=500) },
    mutations: { retry: false },
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
