#include <httplib.h>

int main() {
    httplib::Client client("http://127.0.0.1");
    client.set_connection_timeout(1);
    return 0;
}
