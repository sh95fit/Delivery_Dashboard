import { useSearchParams } from "react-router-dom";

const MESSAGES: Record<string, string> = {
  not_invited: "초대받은 사용자만 이용할 수 있습니다. 관리자에게 초대를 요청하세요.",
  inactive: "비활성화된 계정입니다. 관리자에게 문의하세요.",
  expired: "초대 기간이 만료되었습니다. 관리자에게 재초대를 요청하세요.",
};

export default function LoginPage() {
  const [params] = useSearchParams();
  const code = params.get("error");
  const who = params.get("email");
  const msg = code ? MESSAGES[code] ?? "로그인할 수 없습니다. 관리자에게 문의하세요." : null;

  return (
    <div className="login-wrap">
      <div className="login-card">
        <h1 className="login-title">LunchLab 배송 대시보드</h1>
        {msg ? (
          <>
            <p className="error-box">{msg}</p>
            {who && (
              <p className="login-desc">
                로그인 시도한 계정: <b>{who}</b>
                <br />
                초대 메일을 받은 주소와 다르면 아래 버튼으로 그 주소의 구글 계정을 선택하세요.
              </p>
            )}
          </>
        ) : (
          <p className="login-desc">세션이 없거나 만료되었습니다. 초대받은 구글 계정으로 로그인하세요.</p>
        )}
        <a href={msg ? "/api/auth/login?switch=1" : "/api/auth/login"} className="btn btn-primary login-btn">
          {msg ? "다른 구글 계정으로 로그인" : "구글 계정으로 로그인"}
        </a>
      </div>
    </div>
  );
}
