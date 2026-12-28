FROM nginx:alpine

COPY services/ui/nginx.conf /etc/nginx/conf.d/default.conf
COPY services/ui/src /usr/share/nginx/html

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
